from pathlib import Path
from datetime import datetime, timezone
import json
import sys
import time

import numpy as np
import pandas as pd
import joblib

from sklearn.ensemble import IsolationForest
from sklearn.preprocessing import RobustScaler
from sklearn.pipeline import Pipeline

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from src.database.connection import engine

REPORT_DIR = ROOT / "reports" / "ml"
MODEL_DIR = ROOT / "models"

REPORT_DIR.mkdir(parents=True, exist_ok=True)
MODEL_DIR.mkdir(parents=True, exist_ok=True)

start = time.perf_counter()

WINDOW = 8
Z_THRESHOLD = 3.0
CONTAMINATION = 0.05
RANDOM_STATE = 42

print("\n=== LOADING WEEKLY BUSINESS DATA ===")

data = pd.read_sql_query(
    """
    SELECT
        DATE_TRUNC('week', purchase_date)::date AS week,
        COUNT(*) AS total_orders,
        COUNT(*) FILTER (
            WHERE is_delivered
        ) AS delivered_orders,
        COALESCE(
            SUM(merchandise_value) FILTER (
                WHERE is_delivered
            ), 0
        ) AS delivered_gmv,
        COALESCE(
            AVG(merchandise_value) FILTER (
                WHERE is_delivered
            ), 0
        ) AS average_order_value,
        100.0 * COUNT(*) FILTER (
            WHERE is_canceled
        ) / NULLIF(COUNT(*), 0)
            AS cancellation_rate_pct,
        100.0 * COUNT(*) FILTER (
            WHERE delivery_performance = 'late'
        ) / NULLIF(
            COUNT(*) FILTER (
                WHERE delivery_performance
                    IN ('late', 'on_time')
            ), 0
        ) AS late_delivery_rate_pct
    FROM gold.fact_orders
    WHERE purchase_date >= '2017-01-02'
      AND purchase_date < '2018-08-27'
    GROUP BY 1
    ORDER BY 1
    """,
    engine
)

data["week"] = pd.to_datetime(data["week"])

FEATURES = [
    "delivered_gmv",
    "total_orders",
    "average_order_value",
    "cancellation_rate_pct",
    "late_delivery_rate_pct"
]

data[FEATURES] = data[FEATURES].astype(float)

if data.empty:
    raise RuntimeError("No weekly data available.")

if data[FEATURES].isna().any().any():
    raise RuntimeError("Missing anomaly features.")

if not np.isfinite(
    data[FEATURES].to_numpy()
).all():
    raise RuntimeError("Non-finite anomaly features.")

expected_weeks = pd.date_range(
    data["week"].min(),
    data["week"].max(),
    freq="W-MON"
)

if not data["week"].equals(
    pd.Series(expected_weeks, name="week")
):
    raise RuntimeError("Missing weekly observations.")

print(f"Weekly observations: {len(data)}")
print(f"Start: {data['week'].min().date()}")
print(f"End: {data['week'].max().date()}")

print("\n=== ROLLING Z-SCORE DETECTION ===")

z_columns = []

for feature in FEATURES:

    historical = data[feature].shift(1)

    rolling_mean = historical.rolling(
        WINDOW,
        min_periods=WINDOW
    ).mean()

    rolling_std = historical.rolling(
        WINDOW,
        min_periods=WINDOW
    ).std(ddof=0)

    z_column = f"{feature}_zscore"

    data[z_column] = (
        (data[feature] - rolling_mean) /
        rolling_std.replace(0, np.nan)
    )

    z_columns.append(z_column)

    flags = (
        data[z_column].abs() >= Z_THRESHOLD
    )

    print(
        f"{feature}: "
        f"{int(flags.sum())} flagged weeks"
    )

data["statistical_evaluated"] = (
    data[z_columns].notna().any(axis=1)
)

data["statistical_anomaly"] = (
    data[z_columns].abs()
    .ge(Z_THRESHOLD)
    .any(axis=1)
)

data["max_absolute_zscore"] = (
    data[z_columns].abs().max(axis=1)
)

print("\n=== ISOLATION FOREST ===")

split_index = int(len(data) * 0.70)

train = data.iloc[:split_index].copy()
test = data.iloc[split_index:].copy()

if len(train) < 20 or test.empty:
    raise RuntimeError("Insufficient training data.")

pipeline = Pipeline([
    (
        "scaler",
        RobustScaler()
    ),
    (
        "model",
        IsolationForest(
            n_estimators=150,
            contamination=CONTAMINATION,
            random_state=RANDOM_STATE,
            n_jobs=1
        )
    )
])

pipeline.fit(train[FEATURES])

data["isolation_anomaly_score"] = (
    -pipeline.decision_function(data[FEATURES])
)

data["isolation_anomaly"] = (
    pipeline.predict(data[FEATURES]) == -1
)

data["evaluation_period"] = np.where(
    np.arange(len(data)) < split_index,
    "training",
    "holdout"
)

data["combined_anomaly"] = (
    data["statistical_anomaly"] |
    data["isolation_anomaly"]
)

data["both_methods_flagged"] = (
    data["statistical_anomaly"] &
    data["isolation_anomaly"]
)

def anomaly_indicators(row):

    indicators = []

    for feature in FEATURES:

        z = row[f"{feature}_zscore"]

        if pd.notna(z) and abs(z) >= Z_THRESHOLD:

            direction = "high" if z > 0 else "low"

            indicators.append(
                f"{feature}: {direction}"
            )

    if row["isolation_anomaly"]:

        indicators.append(
            "unusual multivariate pattern"
        )

    return "; ".join(indicators)


data["anomaly_indicators"] = data.apply(
    anomaly_indicators,
    axis=1
)

data["investigation_priority"] = np.select(
    [
        data["both_methods_flagged"],
        data["combined_anomaly"]
    ],
    [
        "high",
        "medium"
    ],
    default="normal"
)

holdout = data[
    data["evaluation_period"] == "holdout"
].copy()

print(f"Training weeks: {len(train)}")
print(f"Holdout weeks: {len(test)}")

print(
    f"Holdout statistical anomalies: "
    f"{int(holdout['statistical_anomaly'].sum())}"
)

print(
    f"Holdout Isolation Forest anomalies: "
    f"{int(holdout['isolation_anomaly'].sum())}"
)

print(
    f"Holdout combined anomalies: "
    f"{int(holdout['combined_anomaly'].sum())}"
)

print("\n=== FLAGGED HOLDOUT WEEKS ===")

flagged = holdout[
    holdout["combined_anomaly"]
].copy()

display_columns = [
    "week",
    "delivered_gmv",
    "total_orders",
    "late_delivery_rate_pct",
    "investigation_priority",
    "anomaly_indicators"
]

if flagged.empty:
    print("No holdout anomalies flagged.")
else:
    print(
        flagged[display_columns].to_string(
            index=False,
            float_format=lambda x: f"{x:.2f}"
        )
    )

data.to_csv(
    REPORT_DIR / "weekly_anomaly_results.csv",
    index=False
)

flagged.to_csv(
    REPORT_DIR / "holdout_anomalies.csv",
    index=False
)

joblib.dump(
    {
        "pipeline": pipeline,
        "features": FEATURES,
        "training_end": str(
            train["week"].max().date()
        ),
        "contamination": CONTAMINATION,
        "random_state": RANDOM_STATE
    },
    MODEL_DIR / "isolation_forest.joblib"
)

metadata = {
    "executed_at": datetime.now(
        timezone.utc
    ).isoformat(),
    "total_weeks": len(data),
    "training_weeks": len(train),
    "holdout_weeks": len(holdout),
    "training_start": str(
        train["week"].min().date()
    ),
    "training_end": str(
        train["week"].max().date()
    ),
    "holdout_start": str(
        holdout["week"].min().date()
    ),
    "holdout_end": str(
        holdout["week"].max().date()
    ),
    "rolling_window_weeks": WINDOW,
    "zscore_threshold": Z_THRESHOLD,
    "isolation_forest_contamination": CONTAMINATION,
    "features": FEATURES,
    "statistical_evaluated_weeks": int(
        data["statistical_evaluated"].sum()
    ),
    "total_statistical_anomalies": int(
        data["statistical_anomaly"].sum()
    ),
    "total_isolation_anomalies": int(
        data["isolation_anomaly"].sum()
    ),
    "total_combined_anomalies": int(
        data["combined_anomaly"].sum()
    ),
    "holdout_statistical_anomalies": int(
        holdout["statistical_anomaly"].sum()
    ),
    "holdout_isolation_anomalies": int(
        holdout["isolation_anomaly"].sum()
    ),
    "holdout_combined_anomalies": int(
        holdout["combined_anomaly"].sum()
    ),
    "holdout_both_methods_flagged": int(
        holdout["both_methods_flagged"].sum()
    ),
    "limitations": [
        "Unsupervised detection without ground truth labels",
        "Flagged weeks require business investigation",
        "Anomalies do not establish fraud or financial loss",
        "Contamination is a model configuration assumption",
        "Historical growth may affect anomaly scores",
        "Delivery outcomes are retrospective, not real-time features",
        "Training-period Isolation Forest scores are in-sample",
        "Rolling Z-score requires prior weekly history"
    ],
    "execution_seconds": round(
        time.perf_counter() - start, 2
    )
}

with open(
    REPORT_DIR / "anomaly_metadata.json",
    "w",
    encoding="utf-8"
) as file:

    json.dump(
        metadata,
        file,
        indent=2
    )

print("\n=== ANOMALY DETECTION METADATA ===")
print(json.dumps(metadata, indent=2))

engine.dispose()

print("\nANOMALY DETECTION COMPLETED SUCCESSFULLY.")
