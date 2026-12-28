from pathlib import Path
from datetime import datetime, timezone
import pandas as pd
import numpy as np
import json
import time

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "raw"
PROCESSED = ROOT / "data" / "processed"
REPORTS = ROOT / "reports"

PROCESSED.mkdir(parents=True, exist_ok=True)
REPORTS.mkdir(parents=True, exist_ok=True)

start = time.perf_counter()
audit = []

TABLES = {
    "customers": "olist_customers_dataset.csv",
    "geolocation": "olist_geolocation_dataset.csv",
    "order_items": "olist_order_items_dataset.csv",
    "payments": "olist_order_payments_dataset.csv",
    "reviews": "olist_order_reviews_dataset.csv",
    "orders": "olist_orders_dataset.csv",
    "products": "olist_products_dataset.csv",
    "sellers": "olist_sellers_dataset.csv",
    "category_translation": "product_category_name_translation.csv"
}

def standardize_text(series):
    return series.astype("string").str.strip().str.lower()

def parse_dates(df, columns):
    for col in columns:
        parsed = pd.to_datetime(df[col], errors="coerce")
        invalid = df[col].notna() & parsed.isna()

        if invalid.any():
            raise ValueError(
                f"{col}: {invalid.sum()} invalid timestamps"
            )

        df[col] = parsed

    return df

def clean_zip(series):
    return series.astype("string").str.zfill(5)

def transform(name, df):

    df.columns = df.columns.str.strip().str.lower()

    if name == "customers":
        df["customer_zip_code_prefix"] = clean_zip(
            df["customer_zip_code_prefix"]
        )
        df["customer_city"] = standardize_text(
            df["customer_city"]
        )
        df["customer_state"] = (
            df["customer_state"].str.strip().str.upper()
        )

    elif name == "geolocation":
        df = df.drop_duplicates().copy()

        df["geolocation_zip_code_prefix"] = clean_zip(
            df["geolocation_zip_code_prefix"]
        )

        df["geolocation_city"] = standardize_text(
            df["geolocation_city"]
        )

        df["geolocation_state"] = (
            df["geolocation_state"].str.strip().str.upper()
        )

        df["valid_coordinates"] = (
            df["geolocation_lat"].between(-90, 90)
            & df["geolocation_lng"].between(-180, 180)
        )

    elif name == "orders":
        date_columns = [
            "order_purchase_timestamp",
            "order_approved_at",
            "order_delivered_carrier_date",
            "order_delivered_customer_date",
            "order_estimated_delivery_date"
        ]

        df = parse_dates(df, date_columns)

        df["order_status"] = standardize_text(
            df["order_status"]
        )

        df["purchase_date"] = (
            df["order_purchase_timestamp"].dt.normalize()
        )

        df["purchase_year"] = (
            df["order_purchase_timestamp"].dt.year
        )

        df["purchase_month"] = (
            df["order_purchase_timestamp"].dt.month
        )

        df["purchase_day_of_week"] = (
            df["order_purchase_timestamp"].dt.day_name()
        )

        df["delivery_days"] = (
            df["order_delivered_customer_date"]
            - df["order_purchase_timestamp"]
        ).dt.total_seconds() / 86400

        df["delivery_delay_days"] = (
            df["order_delivered_customer_date"].dt.normalize()
            - df["order_estimated_delivery_date"].dt.normalize()
        ).dt.days

        eligible = (
            df["order_status"].eq("delivered")
            & df["delivery_delay_days"].notna()
            & df["delivery_days"].ge(0)
        )

        df["delivery_performance"] = np.select(
            [
                eligible & df["delivery_delay_days"].gt(0),
                eligible & df["delivery_delay_days"].le(0)
            ],
            ["late", "on_time"],
            default="not_evaluated"
        )

    elif name == "order_items":
        df = parse_dates(df, ["shipping_limit_date"])

        df["item_total_value"] = (
            df["price"] + df["freight_value"]
        ).round(2)

        df["freight_pct"] = np.divide(
            df["freight_value"].to_numpy(dtype=float),
            df["item_total_value"].to_numpy(dtype=float),
            out=np.full(len(df), np.nan),
            where=df["item_total_value"].to_numpy() > 0
        ) * 100

    elif name == "payments":
        df["payment_type"] = standardize_text(
            df["payment_type"]
        )

    elif name == "reviews":
        df = parse_dates(
            df,
            ["review_creation_date", "review_answer_timestamp"]
        )

        df["has_review_comment"] = (
            df["review_comment_message"]
            .fillna("")
            .str.strip()
            .ne("")
        )

        df["sentiment_category"] = np.select(
            [
                df["review_score"].ge(4),
                df["review_score"].eq(3),
                df["review_score"].le(2)
            ],
            ["positive", "neutral", "negative"],
            default="unknown"
        )

    elif name == "products":
        df = df.rename(columns={
            "product_name_lenght": "product_name_length",
            "product_description_lenght":
                "product_description_length"
        })

        df["product_category_name"] = standardize_text(
            df["product_category_name"]
        )

        df["analytics_category"] = (
            df["product_category_name"].fillna("unknown")
        )

        df["product_volume_cm3"] = (
            df["product_length_cm"]
            * df["product_height_cm"]
            * df["product_width_cm"]
        )

        df["product_weight_kg"] = (
            df["product_weight_g"] / 1000
        )

    elif name == "sellers":
        df["seller_zip_code_prefix"] = clean_zip(
            df["seller_zip_code_prefix"]
        )

        df["seller_city"] = standardize_text(
            df["seller_city"]
        )

        df["seller_state"] = (
            df["seller_state"].str.strip().str.upper()
        )

    elif name == "category_translation":
        for col in df.columns:
            df[col] = standardize_text(df[col])

    return df

for name, filename in TABLES.items():

    table_start = time.perf_counter()

    print(f"\nProcessing: {name}")

    df = pd.read_csv(
        RAW / filename,
        low_memory=False
    )

    original_rows = len(df)
    original_columns = len(df.columns)

    df = transform(name, df)

    output = PROCESSED / f"{name}.parquet"

    df.to_parquet(
        output,
        engine="pyarrow",
        compression="snappy",
        index=False
    )

    audit.append({
        "table": name,
        "input_rows": original_rows,
        "output_rows": len(df),
        "rows_removed": original_rows - len(df),
        "input_columns": original_columns,
        "output_columns": len(df.columns),
        "output_mb": round(
            output.stat().st_size / 1024**2, 2
        ),
        "execution_seconds": round(
            time.perf_counter() - table_start, 3
        )
    })

    print(f"Input rows: {original_rows:,}")
    print(f"Output rows: {len(df):,}")
    print(f"Rows removed: {original_rows - len(df):,}")
    print(f"Saved: {output.name}")

    del df

audit_df = pd.DataFrame(audit)

audit_df.to_csv(
    REPORTS / "etl_audit.csv",
    index=False
)

metadata = {
    "executed_at": datetime.now(timezone.utc).isoformat(),
    "tables_processed": len(audit),
    "input_rows": int(audit_df["input_rows"].sum()),
    "output_rows": int(audit_df["output_rows"].sum()),
    "rows_removed": int(audit_df["rows_removed"].sum()),
    "parquet_size_mb": round(
        audit_df["output_mb"].sum(), 2
    ),
    "execution_seconds": round(
        time.perf_counter() - start, 2
    )
}

(REPORTS / "etl_metadata.json").write_text(
    json.dumps(metadata, indent=2),
    encoding="utf-8"
)

print("\n=== ETL AUDIT SUMMARY ===")
print(audit_df.to_string(index=False))

print("\n=== ETL METADATA ===")
print(json.dumps(metadata, indent=2))

print("\nSilver layer transformation completed.")
