from pathlib import Path
from datetime import datetime, timezone
from dotenv import load_dotenv
from psycopg import sql
import psycopg
import json
import time
import os

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")

start = time.perf_counter()

connection = psycopg.connect(
    host=os.environ["POSTGRES_HOST"],
    port=int(os.environ["POSTGRES_PORT"]),
    dbname=os.environ["POSTGRES_DB"],
    user=os.environ["POSTGRES_USER"],
    password=os.environ["POSTGRES_PASSWORD"]
)

table_mapping = {
    "dim_customer": "customers",
    "dim_product": "products",
    "dim_seller": "sellers",
    "fact_orders": "orders",
    "fact_order_items": "order_items",
    "fact_payments": "payments",
    "fact_reviews": "reviews"
}

audit = []
financial_checks = []

try:
    with connection.transaction():
        with connection.cursor() as cur:

            cur.execute("""
                SELECT COUNT(*)
                FROM information_schema.tables
                WHERE table_schema = 'gold'
            """)

            if cur.fetchone()[0] != 0:
                raise RuntimeError(
                    "Gold objects already exist. "
                    "Stopping to protect existing data."
                )

            print("Building Gold dimensional warehouse...")

            script = (
                ROOT / "sql" / "01_gold_warehouse.sql"
            ).read_text(encoding="utf-8-sig")

            cur.execute(script)

            print("\n=== GOLD TABLE RECONCILIATION ===")

            for gold_table, silver_table in table_mapping.items():

                cur.execute(
                    sql.SQL(
                        "SELECT COUNT(*) FROM silver.{}"
                    ).format(sql.Identifier(silver_table))
                )
                source_count = cur.fetchone()[0]

                cur.execute(
                    sql.SQL(
                        "SELECT COUNT(*) FROM gold.{}"
                    ).format(sql.Identifier(gold_table))
                )
                target_count = cur.fetchone()[0]

                if source_count != target_count:
                    raise RuntimeError(
                        f"Row count mismatch: {gold_table}"
                    )

                audit.append({
                    "table": gold_table,
                    "rows": target_count,
                    "reconciled": True
                })

                print(
                    f"[PASS] {gold_table}: "
                    f"{target_count:,} rows"
                )

            for table in ["dim_date", "dim_geography"]:

                cur.execute(
                    sql.SQL(
                        "SELECT COUNT(*) FROM gold.{}"
                    ).format(sql.Identifier(table))
                )

                count = cur.fetchone()[0]

                if count == 0:
                    raise RuntimeError(f"Empty dimension: {table}")

                audit.append({
                    "table": table,
                    "rows": count,
                    "reconciled": None
                })

                print(f"[CREATED] {table}: {count:,} rows")

            print("\n=== FINANCIAL INTEGRITY ===")

            checks = [
                (
                    "Merchandise value",
                    "SELECT SUM(price) FROM silver.order_items",
                    "SELECT SUM(merchandise_value) FROM gold.fact_orders"
                ),
                (
                    "Freight value",
                    "SELECT SUM(freight_value) FROM silver.order_items",
                    "SELECT SUM(freight_value) FROM gold.fact_orders"
                ),
                (
                    "Payment value",
                    "SELECT SUM(payment_value) FROM silver.payments",
                    "SELECT SUM(payment_total) FROM gold.fact_orders"
                ),
                (
                    "Item total",
                    "SELECT SUM(item_total_value) FROM silver.order_items",
                    "SELECT SUM(item_total) FROM gold.fact_orders"
                )
            ]

            for name, source_query, target_query in checks:

                cur.execute(source_query)
                source_value = cur.fetchone()[0]

                cur.execute(target_query)
                target_value = cur.fetchone()[0]

                if source_value != target_value:
                    raise RuntimeError(
                        f"Financial mismatch: {name}"
                    )

                financial_checks.append({
                    "metric": name,
                    "source": str(source_value),
                    "target": str(target_value),
                    "status": "PASS"
                })

                print(
                    f"[PASS] {name}: "
                    f"R$ {target_value:,.2f}"
                )

            print("\n=== RECONCILIATION STATUS ===")

            cur.execute("""
                SELECT reconciliation_status, COUNT(*)
                FROM gold.fact_orders
                GROUP BY reconciliation_status
                ORDER BY COUNT(*) DESC
            """)

            reconciliation = dict(cur.fetchall())

            for status, count in reconciliation.items():
                print(f"{status}: {count:,}")

            print("\n=== GEOGRAPHIC COVERAGE ===")

            cur.execute("""
                SELECT COUNT(*), COUNT(latitude)
                FROM gold.dim_customer
            """)

            total, mapped = cur.fetchone()
            coverage = round(mapped / total * 100, 2)

            print(f"Customers: {total:,}")
            print(f"Mapped customers: {mapped:,}")
            print(f"Coverage: {coverage:.2f}%")

    metadata = {
        "executed_at": datetime.now(timezone.utc).isoformat(),
        "gold_tables": len(audit),
        "table_audit": audit,
        "financial_checks": financial_checks,
        "reconciliation_status": reconciliation,
        "geographic_coverage_pct": coverage,
        "execution_seconds": round(
            time.perf_counter() - start, 2
        )
    }

    (ROOT / "reports" / "gold_warehouse_metadata.json").write_text(
        json.dumps(metadata, indent=2),
        encoding="utf-8"
    )

    print("\n=== GOLD WAREHOUSE METADATA ===")
    print(json.dumps(metadata, indent=2))

    print("\nGOLD WAREHOUSE COMPLETED SUCCESSFULLY.")

finally:
    connection.close()

