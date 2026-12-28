from pathlib import Path
from datetime import datetime, timezone
from io import StringIO
from dotenv import load_dotenv
import pandas as pd
import psycopg
from psycopg import sql
import os
import json
import time

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data" / "processed"
REPORTS = ROOT / "reports"

load_dotenv(ROOT / ".env")

start = time.perf_counter()
audit = []

TABLE_ORDER = [
    "customers",
    "sellers",
    "category_translation",
    "products",
    "geolocation",
    "orders",
    "order_items",
    "payments",
    "reviews"
]

PRIMARY_KEYS = {
    "customers": ["customer_id"],
    "sellers": ["seller_id"],
    "products": ["product_id"],
    "orders": ["order_id"],
    "order_items": ["order_id", "order_item_id"],
    "payments": ["order_id", "payment_sequential"],
    "category_translation": ["product_category_name"],
    "reviews": ["review_row_id"],
    "geolocation": ["geolocation_row_id"]
}

FOREIGN_KEYS = [
    ("orders", "customer_id", "customers", "customer_id"),
    ("order_items", "order_id", "orders", "order_id"),
    ("order_items", "product_id", "products", "product_id"),
    ("order_items", "seller_id", "sellers", "seller_id"),
    ("payments", "order_id", "orders", "order_id"),
    ("reviews", "order_id", "orders", "order_id")
]

INDEXES = {
    "customers": [
        "customer_unique_id",
        "customer_zip_code_prefix",
        "customer_state"
    ],
    "sellers": [
        "seller_zip_code_prefix",
        "seller_state"
    ],
    "products": ["product_category_name"],
    "orders": [
        "customer_id",
        "order_status",
        "order_purchase_timestamp",
        "purchase_date"
    ],
    "order_items": ["product_id", "seller_id"],
    "payments": ["payment_type"],
    "reviews": ["order_id", "review_id"],
    "geolocation": ["geolocation_zip_code_prefix"]
}

MONEY_COLUMNS = {
    "price",
    "freight_value",
    "item_total_value",
    "payment_value"
}

def postgres_type(column, series):

    if column in MONEY_COLUMNS:
        return "NUMERIC(18,2)"

    if column.endswith("zip_code_prefix"):
        return "VARCHAR(5)"

    if column == "purchase_date":
        return "DATE"

    if pd.api.types.is_bool_dtype(series.dtype):
        return "BOOLEAN"

    if pd.api.types.is_integer_dtype(series.dtype):
        return "BIGINT"

    if pd.api.types.is_float_dtype(series.dtype):
        return "DOUBLE PRECISION"

    if pd.api.types.is_datetime64_any_dtype(series.dtype):
        return "TIMESTAMP"

    return "TEXT"

quality = json.loads(
    (REPORTS / "data_quality_metadata.json")
    .read_text(encoding="utf-8")
)

if quality["failed"] != 0:
    raise RuntimeError("Data quality gate has failed.")

connection = psycopg.connect(
    host=os.environ["POSTGRES_HOST"],
    port=int(os.environ["POSTGRES_PORT"]),
    dbname=os.environ["POSTGRES_DB"],
    user=os.environ["POSTGRES_USER"],
    password=os.environ["POSTGRES_PASSWORD"]
)

try:
    with connection.transaction():
        with connection.cursor() as cur:

            cur.execute(
                "CREATE SCHEMA IF NOT EXISTS silver"
            )
            cur.execute(
                "CREATE SCHEMA IF NOT EXISTS gold"
            )
            cur.execute(
                "CREATE SCHEMA IF NOT EXISTS analytics"
            )

            # Drop only managed Silver tables.
            # No CASCADE: dependent objects are protected.
            for table in reversed(TABLE_ORDER):
                cur.execute(
                    sql.SQL(
                        "DROP TABLE IF EXISTS silver.{}"
                    ).format(sql.Identifier(table))
                )

            for table in TABLE_ORDER:

                table_start = time.perf_counter()

                df = pd.read_parquet(
                    DATA / f"{table}.parquet"
                )

                if table in {"reviews", "geolocation"}:
                    surrogate = (
                        "review_row_id"
                        if table == "reviews"
                        else "geolocation_row_id"
                    )

                    df.insert(
                        0,
                        surrogate,
                        range(1, len(df) + 1)
                    )

                definitions = [
                    sql.SQL("{} {}").format(
                        sql.Identifier(column),
                        sql.SQL(
                            postgres_type(column, df[column])
                        )
                    )
                    for column in df.columns
                ]

                key_columns = sql.SQL(", ").join(
                    sql.Identifier(column)
                    for column in PRIMARY_KEYS[table]
                )

                definitions.append(
                    sql.SQL("PRIMARY KEY ({})").format(
                        key_columns
                    )
                )

                create_statement = sql.SQL(
                    "CREATE TABLE silver.{} ({})"
                ).format(
                    sql.Identifier(table),
                    sql.SQL(", ").join(definitions)
                )

                cur.execute(create_statement)

                columns = sql.SQL(", ").join(
                    sql.Identifier(column)
                    for column in df.columns
                )

                copy_statement = sql.SQL(
                    "COPY silver.{} ({}) "
                    "FROM STDIN WITH (FORMAT CSV, NULL {})"
                ).format(
                    sql.Identifier(table),
                    columns,
                    sql.Literal(r"\N")
                )

                # Protect the explicit NULL marker.
                for column in df.select_dtypes(
                    include=["object", "string"]
                ).columns:
                    if df[column].eq(r"\N").any():
                        raise ValueError(
                            f"NULL marker collision: {table}.{column}"
                        )

                chunk_size = 50000

                with cur.copy(copy_statement) as copy:
                    for offset in range(
                        0, len(df), chunk_size
                    ):
                        buffer = StringIO()

                        df.iloc[
                            offset:offset + chunk_size
                        ].to_csv(
                            buffer,
                            index=False,
                            header=False,
                            na_rep=r"\N"
                        )

                        copy.write(buffer.getvalue())

                cur.execute(
                    sql.SQL(
                        "SELECT COUNT(*) FROM silver.{}"
                    ).format(sql.Identifier(table))
                )

                loaded_rows = cur.fetchone()[0]

                if loaded_rows != len(df):
                    raise RuntimeError(
                        f"Row count mismatch: {table}"
                    )

                audit.append({
                    "table": table,
                    "source_rows": len(df),
                    "loaded_rows": loaded_rows,
                    "execution_seconds": round(
                        time.perf_counter() - table_start,
                        3
                    )
                })

                print(
                    f"[LOADED] {table}: "
                    f"{loaded_rows:,} rows"
                )

                del df

            print("\n=== FOREIGN KEY CONSTRAINTS ===")

            for child, column, parent, parent_column in FOREIGN_KEYS:

                constraint = f"fk_{child}_{column}"

                cur.execute(
                    sql.SQL(
                        "ALTER TABLE silver.{} "
                        "ADD CONSTRAINT {} "
                        "FOREIGN KEY ({}) "
                        "REFERENCES silver.{} ({})"
                    ).format(
                        sql.Identifier(child),
                        sql.Identifier(constraint),
                        sql.Identifier(column),
                        sql.Identifier(parent),
                        sql.Identifier(parent_column)
                    )
                )

                print(f"[CREATED] {constraint}")

            print("\n=== DATABASE INDEXES ===")

            for table, columns in INDEXES.items():
                for column in columns:

                    index_name = f"idx_{table}_{column}"

                    cur.execute(
                        sql.SQL(
                            "CREATE INDEX {} "
                            "ON silver.{} ({})"
                        ).format(
                            sql.Identifier(index_name),
                            sql.Identifier(table),
                            sql.Identifier(column)
                        )
                    )

                    print(f"[CREATED] {index_name}")

            print("\n=== TABLE STATISTICS ===")

            for table in TABLE_ORDER:
                cur.execute(
                    sql.SQL(
                        "ANALYZE silver.{}"
                    ).format(sql.Identifier(table))
                )

            cur.execute("""
                SELECT pg_database_size(current_database())
            """)

            database_size = cur.fetchone()[0]

    audit_df = pd.DataFrame(audit)

    audit_df.to_csv(
        REPORTS / "database_load_audit.csv",
        index=False
    )

    metadata = {
        "executed_at": datetime.now(timezone.utc).isoformat(),
        "tables_loaded": len(audit),
        "source_rows": int(
            audit_df["source_rows"].sum()
        ),
        "loaded_rows": int(
            audit_df["loaded_rows"].sum()
        ),
        "foreign_keys": len(FOREIGN_KEYS),
        "indexes_created": sum(
            len(columns)
            for columns in INDEXES.values()
        ),
        "database_size_mb": round(
            database_size / 1024**2, 2
        ),
        "execution_seconds": round(
            time.perf_counter() - start, 2
        )
    }

    (REPORTS / "database_load_metadata.json").write_text(
        json.dumps(metadata, indent=2),
        encoding="utf-8"
    )

    print("\n=== DATABASE LOAD AUDIT ===")
    print(audit_df.to_string(index=False))

    print("\n=== DATABASE LOAD METADATA ===")
    print(json.dumps(metadata, indent=2))

    print("\nDATABASE LOAD COMPLETED SUCCESSFULLY.")

except Exception:
    connection.rollback()
    print("\nDatabase load failed. Transaction rolled back.")
    raise

finally:
    connection.close()

