from pathlib import Path
from datetime import datetime, timezone
import pandas as pd
import numpy as np
import pandera.pandas as pa
import json
import time

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data" / "processed"
REPORTS = ROOT / "reports"

REPORTS.mkdir(parents=True, exist_ok=True)

start = time.perf_counter()
results = []

tables = {
    file.stem: pd.read_parquet(file)
    for file in sorted(DATA.glob("*.parquet"))
}

required_tables = {
    "customers", "geolocation", "order_items",
    "payments", "reviews", "orders", "products",
    "sellers", "category_translation"
}

if not required_tables.issubset(tables):
    raise RuntimeError("Required Silver tables are missing.")

def record(check, table, failures, severity="critical"):
    failures = int(failures)

    status = (
        "PASS" if failures == 0
        else "WARN" if severity == "warning"
        else "FAIL"
    )

    results.append({
        "check": check,
        "table": table,
        "severity": severity,
        "failures": failures,
        "status": status
    })

    print(
        f"[{status}] {table} | "
        f"{check} | failures={failures:,}"
    )

def validate_key(table, columns):
    df = tables[table]

    record(
        "Null key: " + ", ".join(columns),
        table,
        df[columns].isna().any(axis=1).sum()
    )

    record(
        "Duplicate key: " + ", ".join(columns),
        table,
        df.duplicated(subset=columns).sum()
    )

def validate_fk(child, child_col, parent, parent_col):
    df = tables[child]

    missing = (
        df[child_col].notna()
        & ~df[child_col].isin(tables[parent][parent_col])
    )

    record(
        f"Foreign key: {child_col} -> {parent}",
        child,
        missing.sum()
    )

def validate_schema(table, schema):
    try:
        schema.validate(tables[table], lazy=True)
        record("Pandera schema", table, 0)

    except pa.errors.SchemaErrors as exc:
        record(
            "Pandera schema",
            table,
            len(exc.failure_cases)
        )

        exc.failure_cases.to_csv(
            REPORTS / f"schema_errors_{table}.csv",
            index=False
        )

print("\n=== PRIMARY AND COMPOSITE KEYS ===")

keys = {
    "customers": ["customer_id"],
    "orders": ["order_id"],
    "products": ["product_id"],
    "sellers": ["seller_id"],
    "order_items": ["order_id", "order_item_id"],
    "payments": ["order_id", "payment_sequential"],
    "category_translation": ["product_category_name"]
}

for table, columns in keys.items():
    validate_key(table, columns)

print("\n=== REFERENTIAL INTEGRITY ===")

relationships = [
    ("orders", "customer_id", "customers", "customer_id"),
    ("order_items", "order_id", "orders", "order_id"),
    ("order_items", "product_id", "products", "product_id"),
    ("order_items", "seller_id", "sellers", "seller_id"),
    ("payments", "order_id", "orders", "order_id"),
    ("reviews", "order_id", "orders", "order_id")
]

for relationship in relationships:
    validate_fk(*relationship)

print("\n=== PANDERA SCHEMA VALIDATION ===")

schemas = {
    "order_items": pa.DataFrameSchema({
        "order_item_id": pa.Column(
            int, pa.Check.ge(1)
        ),
        "price": pa.Column(
            float, pa.Check.ge(0)
        ),
        "freight_value": pa.Column(
            float, pa.Check.ge(0)
        ),
        "item_total_value": pa.Column(
            float, pa.Check.ge(0)
        )
    }),

    "payments": pa.DataFrameSchema({
        "payment_sequential": pa.Column(
            int, pa.Check.ge(1)
        ),
        "payment_installments": pa.Column(
            int, pa.Check.ge(0)
        ),
        "payment_value": pa.Column(
            float, pa.Check.ge(0)
        )
    }),

    "reviews": pa.DataFrameSchema({
        "review_score": pa.Column(
            int, pa.Check.in_range(1, 5)
        )
    }),

    "orders": pa.DataFrameSchema({
        "order_purchase_timestamp": pa.Column(
            pa.DateTime, nullable=False, coerce=True
        ),
        "order_estimated_delivery_date": pa.Column(
            pa.DateTime, nullable=False, coerce=True
        )
    })
}

for table, schema in schemas.items():
    validate_schema(table, schema)

print("\n=== BUSINESS RULE VALIDATION ===")

orders = tables["orders"]
reviews = tables["reviews"]
products = tables["products"]
geo = tables["geolocation"]

record(
    "Repeated review IDs",
    "reviews",
    reviews.duplicated("review_id").sum(),
    "warning"
)

record(
    "Repeated order IDs in reviews",
    "reviews",
    reviews.duplicated("order_id").sum(),
    "warning"
)

record(
    "Delivered orders missing delivery timestamp",
    "orders",
    (
        orders["order_status"].eq("delivered")
        & orders["order_delivered_customer_date"].isna()
    ).sum(),
    "warning"
)

record(
    "Negative delivery duration",
    "orders",
    orders["delivery_days"].lt(0).sum(),
    "warning"
)

record(
    "Approval before purchase",
    "orders",
    (
        orders["order_approved_at"]
        < orders["order_purchase_timestamp"]
    ).sum(),
    "warning"
)

record(
    "Carrier delivery before purchase",
    "orders",
    (
        orders["order_delivered_carrier_date"]
        < orders["order_purchase_timestamp"]
    ).sum(),
    "warning"
)

record(
    "Invalid geographic coordinates",
    "geolocation",
    (~geo["valid_coordinates"]).sum(),
    "warning"
)

for table, column in [
    ("customers", "customer_zip_code_prefix"),
    ("sellers", "seller_zip_code_prefix"),
    ("geolocation", "geolocation_zip_code_prefix")
]:
    record(
        "Invalid ZIP prefix",
        table,
        (
            ~tables[table][column]
            .str.fullmatch(r"[0-9]{5}", na=False)
        ).sum()
    )

translation = tables["category_translation"]

untranslated = (
    products["product_category_name"].notna()
    & ~products["product_category_name"].isin(
        translation["product_category_name"]
    )
)

record(
    "Products without English category mapping",
    "products",
    untranslated.sum(),
    "warning"
)

print("\n=== FINANCIAL RECONCILIATION ===")

item_totals = (
    tables["order_items"]
    .groupby("order_id", as_index=False)
    .agg(
        merchandise_value=("price", "sum"),
        freight_value=("freight_value", "sum"),
        item_total=("item_total_value", "sum")
    )
)

payment_totals = (
    tables["payments"]
    .groupby("order_id", as_index=False)
    .agg(payment_total=("payment_value", "sum"))
)

reconciliation = (
    orders[["order_id", "order_status"]]
    .merge(
        item_totals,
        on="order_id",
        how="left",
        validate="one_to_one"
    )
    .merge(
        payment_totals,
        on="order_id",
        how="left",
        validate="one_to_one"
    )
)

reconciliation["difference"] = (
    reconciliation["payment_total"]
    - reconciliation["item_total"]
).round(2)

comparable = (
    reconciliation["item_total"].notna()
    & reconciliation["payment_total"].notna()
)

mismatch = (
    comparable
    & reconciliation["difference"].abs().gt(0.01)
)

record(
    "Payment and item total mismatch",
    "orders",
    mismatch.sum(),
    "warning"
)

record(
    "Orders without items",
    "orders",
    reconciliation["item_total"].isna().sum(),
    "warning"
)

record(
    "Orders without payments",
    "orders",
    reconciliation["payment_total"].isna().sum(),
    "warning"
)

financial_summary = {
    "merchandise_value_brl": round(
        float(item_totals["merchandise_value"].sum()), 2
    ),
    "freight_value_brl": round(
        float(item_totals["freight_value"].sum()), 2
    ),
    "item_total_brl": round(
        float(item_totals["item_total"].sum()), 2
    ),
    "payment_total_brl": round(
        float(payment_totals["payment_total"].sum()), 2
    ),
    "comparable_orders": int(comparable.sum()),
    "mismatched_orders": int(mismatch.sum())
}

reconciliation.loc[
    mismatch
    | reconciliation["item_total"].isna()
    | reconciliation["payment_total"].isna()
].to_csv(
    REPORTS / "financial_exceptions.csv",
    index=False
)

print(json.dumps(financial_summary, indent=2))

print("\n=== ORDER STATUS DISTRIBUTION ===")
print(orders["order_status"].value_counts().to_string())

print("\n=== VALIDATION SUMMARY ===")

report = pd.DataFrame(results)

report.to_csv(
    REPORTS / "data_quality_report.csv",
    index=False
)

metadata = {
    "executed_at": datetime.now(timezone.utc).isoformat(),
    "total_checks": len(report),
    "passed": int(report["status"].eq("PASS").sum()),
    "warnings": int(report["status"].eq("WARN").sum()),
    "failed": int(report["status"].eq("FAIL").sum()),
    "execution_seconds": round(
        time.perf_counter() - start, 2
    ),
    "financial_summary": financial_summary
}

(REPORTS / "data_quality_metadata.json").write_text(
    json.dumps(metadata, indent=2),
    encoding="utf-8"
)

print(json.dumps(metadata, indent=2))

if metadata["failed"] > 0:
    raise SystemExit(
        "QUALITY GATE FAILED: Resolve critical errors."
    )

print("\nQUALITY GATE PASSED.")
print("Data is eligible for database loading.")

