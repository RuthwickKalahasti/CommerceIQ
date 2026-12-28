from pathlib import Path
from datetime import datetime, timezone
import json
import sys
import time

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from src.database.connection import engine

REPORT_DIR = ROOT / "reports" / "ml"
REPORT_DIR.mkdir(parents=True, exist_ok=True)

start = time.perf_counter()

print("\n=== MONTHLY TRAINING DATA ===")

monthly = pd.read_sql_query(
    """
    SELECT
        DATE_TRUNC('month', purchase_date)::date AS month,
        COUNT(*) AS total_orders,
        COUNT(*) FILTER (
            WHERE is_delivered
        ) AS delivered_orders,
        COALESCE(
            SUM(merchandise_value) FILTER (
                WHERE is_delivered
            ), 0
        ) AS delivered_gmv
    FROM gold.fact_orders
    GROUP BY 1
    ORDER BY 1
    """,
    engine
)

print(monthly.to_string(index=False))

monthly.to_csv(
    REPORT_DIR / "monthly_training_profile.csv",
    index=False
)

print("\n=== DELIVERY CLASS DISTRIBUTION ===")

delivery = pd.read_sql_query(
    """
    SELECT
        delivery_performance,
        COUNT(*) AS orders
    FROM gold.fact_orders
    GROUP BY delivery_performance
    ORDER BY orders DESC
    """,
    engine
)

delivery["percentage"] = (
    delivery["orders"] /
    delivery["orders"].sum() * 100
).round(2)

print(delivery.to_string(index=False))

print("\n=== DELIVERY MODEL ELIGIBILITY ===")

eligibility = pd.read_sql_query(
    """
    SELECT
        COUNT(*) AS eligible_orders,
        COUNT(*) FILTER (
            WHERE delivery_performance = 'late'
        ) AS late_orders,
        COUNT(*) FILTER (
            WHERE delivery_performance = 'on_time'
        ) AS on_time_orders,
        MIN(purchase_date) AS earliest_purchase,
        MAX(purchase_date) AS latest_purchase
    FROM gold.fact_orders
    WHERE is_delivered
      AND delivery_performance IN ('late', 'on_time')
      AND delivery_days IS NOT NULL
      AND delivery_days >= 0
      AND order_estimated_delivery_date IS NOT NULL
    """,
    engine
)

print(eligibility.to_string(index=False))

eligible = int(eligibility.iloc[0]["eligible_orders"])
late = int(eligibility.iloc[0]["late_orders"])

if eligible == 0:
    raise RuntimeError("No eligible delivery training records.")

late_rate = round(late / eligible * 100, 2)

print(f"\nLate delivery class rate: {late_rate}%")

print("\n=== MONTHLY DELIVERY MODEL DISTRIBUTION ===")

delivery_monthly = pd.read_sql_query(
    """
    SELECT
        DATE_TRUNC('month', purchase_date)::date AS month,
        COUNT(*) AS eligible_orders,
        COUNT(*) FILTER (
            WHERE delivery_performance = 'late'
        ) AS late_orders,
        ROUND(
            100.0 * COUNT(*) FILTER (
                WHERE delivery_performance = 'late'
            ) / NULLIF(COUNT(*), 0),
            2
        ) AS late_rate_pct
    FROM gold.fact_orders
    WHERE is_delivered
      AND delivery_performance IN ('late', 'on_time')
      AND delivery_days IS NOT NULL
      AND delivery_days >= 0
      AND order_estimated_delivery_date IS NOT NULL
    GROUP BY 1
    ORDER BY 1
    """,
    engine
)

print(delivery_monthly.to_string(index=False))

delivery_monthly.to_csv(
    REPORT_DIR / "delivery_training_profile.csv",
    index=False
)

print("\n=== AVAILABLE FEATURE COLUMNS ===")

schema = pd.read_sql_query(
    """
    SELECT
        table_name,
        column_name,
        data_type
    FROM information_schema.columns
    WHERE table_schema = 'gold'
      AND table_name IN (
          'fact_orders',
          'fact_order_items',
          'dim_customer',
          'dim_seller',
          'dim_product'
      )
    ORDER BY table_name, ordinal_position
    """,
    engine
)

print(schema.to_string(index=False))

schema.to_csv(
    REPORT_DIR / "feature_schema.csv",
    index=False
)

metadata = {
    "executed_at": datetime.now(timezone.utc).isoformat(),
    "monthly_observations": len(monthly),
    "eligible_delivery_orders": eligible,
    "late_delivery_orders": late,
    "late_delivery_rate_pct": late_rate,
    "available_feature_columns": len(schema),
    "execution_seconds": round(
        time.perf_counter() - start, 2
    )
}

with open(
    REPORT_DIR / "ml_profile_metadata.json",
    "w",
    encoding="utf-8"
) as file:
    json.dump(metadata, file, indent=2)

print("\n=== ML PROFILE METADATA ===")
print(json.dumps(metadata, indent=2))

engine.dispose()

print("\nML DATA PROFILING COMPLETED SUCCESSFULLY.")
