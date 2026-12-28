from pathlib import Path
from datetime import datetime, timezone
import json
import sys
import time

import numpy as np
import pandas as pd
import joblib

from sklearn.compose import ColumnTransformer
from sklearn.preprocessing import OneHotEncoder, StandardScaler
from sklearn.impute import SimpleImputer
from sklearn.pipeline import Pipeline
from sklearn.linear_model import LogisticRegression
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import (
    accuracy_score,
    balanced_accuracy_score,
    precision_score,
    recall_score,
    f1_score,
    roc_auc_score,
    average_precision_score,
    confusion_matrix,
    roc_curve,
    precision_recall_curve
)
from sklearn.inspection import permutation_importance

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from src.database.connection import engine

REPORT_DIR = ROOT / "reports" / "ml"
MODEL_DIR = ROOT / "models"

REPORT_DIR.mkdir(parents=True, exist_ok=True)
MODEL_DIR.mkdir(parents=True, exist_ok=True)

RANDOM_STATE = 42
start = time.perf_counter()

print("\n=== LOADING DELIVERY TRAINING DATA ===")

data = pd.read_sql_query(
    """
    WITH item_features AS (
        SELECT
            i.order_id,
            SUM(p.product_weight_kg) AS total_weight_kg,
            AVG(p.product_volume_cm3) AS avg_product_volume,
            AVG(
                CASE
                    WHEN s.state <> c.state THEN 1.0
                    ELSE 0.0
                END
            ) AS interstate_item_share
        FROM gold.fact_order_items i
        JOIN gold.dim_product p USING (product_id)
        JOIN gold.dim_seller s USING (seller_id)
        JOIN gold.dim_customer c USING (customer_id)
        GROUP BY i.order_id
    )
    SELECT
        o.order_id,
        o.purchase_date,
        o.order_delivered_customer_date AS outcome_available_at,
        c.state AS customer_state,

        EXTRACT(
            MONTH FROM o.order_purchase_timestamp
        )::integer AS purchase_month,

        EXTRACT(
            ISODOW FROM o.order_purchase_timestamp
        )::integer AS purchase_weekday,

        EXTRACT(
            HOUR FROM o.order_purchase_timestamp
        )::integer AS purchase_hour,

        o.item_count,
        o.product_count,
        o.seller_count,
        o.merchandise_value,
        o.freight_value,

        CASE
            WHEN o.item_total > 0
            THEN o.freight_value / o.item_total
        END AS freight_share,

        EXTRACT(
            EPOCH FROM (
                o.order_estimated_delivery_date
                - o.order_purchase_timestamp
            )
        ) / 86400.0 AS estimated_delivery_days,

        i.total_weight_kg,
        i.avg_product_volume,
        i.interstate_item_share,

        CASE
            WHEN o.delivery_performance = 'late'
                THEN 1
            ELSE 0
        END AS target

    FROM gold.fact_orders o
    JOIN gold.dim_customer c USING (customer_id)
    LEFT JOIN item_features i USING (order_id)

    WHERE o.is_delivered
      AND o.delivery_performance IN ('late', 'on_time')
      AND o.delivery_days >= 0
      AND o.order_estimated_delivery_date
          >= o.order_purchase_timestamp
      AND o.purchase_date >= '2017-01-01'
      AND o.purchase_date < '2018-09-01'

    ORDER BY o.purchase_date, o.order_id
    """,
    engine
)

if data.empty:
    raise RuntimeError("No eligible delivery records.")

data["purchase_date"] = pd.to_datetime(
    data["purchase_date"]
)

data["outcome_available_at"] = pd.to_datetime(
    data["outcome_available_at"]
)

data["target"] = data["target"].astype(int)

if data["order_id"].duplicated().any():
    raise RuntimeError("Duplicate order-level ML records.")

NUMERIC_FEATURES = [
    "item_count",
    "product_count",
    "seller_count",
    "merchandise_value",
    "freight_value",
    "freight_share",
    "estimated_delivery_days",
    "total_weight_kg",
    "avg_product_volume",
    "interstate_item_share"
]

CATEGORICAL_FEATURES = [
    "customer_state",
    "purchase_month",
    "purchase_weekday",
    "purchase_hour"
]

FEATURES = NUMERIC_FEATURES + CATEGORICAL_FEATURES

for column in NUMERIC_FEATURES:
    data[column] = pd.to_numeric(
        data[column],
        errors="coerce"
    ).astype(float)

data[NUMERIC_FEATURES] = (
    data[NUMERIC_FEATURES]
    .replace([np.inf, -np.inf], np.nan)
)

for column in CATEGORICAL_FEATURES:
    data[column] = (
        data[column]
        .astype("string")
        .fillna("unknown")
        .astype(str)
    )

print(f"Eligible modeling records: {len(data):,}")
print(f"Selected features: {len(FEATURES)}")
print(f"Late orders: {data['target'].sum():,}")
print(f"Late rate: {data['target'].mean() * 100:.2f}%")

# Chronological split with outcome availability controls.
# December 2017 and March 2018 act as buffer periods.

train = data.loc[
    (data["purchase_date"] < "2017-12-01")
    & (data["outcome_available_at"] < "2018-01-01")
].copy()

validation = data.loc[
    (data["purchase_date"] >= "2018-01-01")
    & (data["purchase_date"] < "2018-03-01")
    & (data["outcome_available_at"] < "2018-04-01")
].copy()

test = data.loc[
    data["purchase_date"] >= "2018-04-01"
].copy()

print("\n=== TEMPORAL DATA SPLIT ===")

split_audit = []

for name, frame in [
    ("training", train),
    ("validation", validation),
    ("test", test)
]:
    if frame.empty or frame["target"].nunique() != 2:
        raise RuntimeError(
            f"Invalid class distribution: {name}"
        )

    record = {
        "split": name,
        "records": len(frame),
        "late_orders": int(frame["target"].sum()),
        "late_rate_pct": float(
            frame["target"].mean() * 100
        ),
        "start_date": str(
            frame["purchase_date"].min().date()
        ),
        "end_date": str(
            frame["purchase_date"].max().date()
        )
    }

    split_audit.append(record)

    print(
        f"{name}: {len(frame):,} orders | "
        f"late={record['late_rate_pct']:.2f}% | "
        f"{record['start_date']} to {record['end_date']}"
    )

pd.DataFrame(split_audit).to_csv(
    REPORT_DIR / "delivery_split_audit.csv",
    index=False
)

excluded = len(data) - len(train) - len(validation) - len(test)

print(f"Buffer or immature-label records excluded: {excluded:,}")

X_train = train[FEATURES]
y_train = train["target"]

X_val = validation[FEATURES]
y_val = validation["target"]

X_test = test[FEATURES]
y_test = test["target"]


def make_preprocessor():

    numeric = Pipeline([
        ("imputer", SimpleImputer(strategy="median")),
        ("scaler", StandardScaler())
    ])

    categorical = Pipeline([
        (
            "encoder",
            OneHotEncoder(
                handle_unknown="ignore",
                sparse_output=True
            )
        )
    ])

    return ColumnTransformer([
        ("numeric", numeric, NUMERIC_FEATURES),
        (
            "categorical",
            categorical,
            CATEGORICAL_FEATURES
        )
    ])


def evaluate(actual, scores, threshold):

    prediction = (scores >= threshold).astype(int)

    tn, fp, fn, tp = confusion_matrix(
        actual,
        prediction,
        labels=[0, 1]
    ).ravel()

    return {
        "accuracy": float(
            accuracy_score(actual, prediction)
        ),
        "balanced_accuracy": float(
            balanced_accuracy_score(actual, prediction)
        ),
        "precision": float(
            precision_score(
                actual, prediction, zero_division=0
            )
        ),
        "recall": float(
            recall_score(
                actual, prediction, zero_division=0
            )
        ),
        "f1": float(
            f1_score(
                actual, prediction, zero_division=0
            )
        ),
        "roc_auc": float(
            roc_auc_score(actual, scores)
        ),
        "average_precision": float(
            average_precision_score(actual, scores)
        ),
        "true_negative": int(tn),
        "false_positive": int(fp),
        "false_negative": int(fn),
        "true_positive": int(tp),
        "alerts": int(prediction.sum())
    }


def choose_threshold(actual, scores):

    precision, recall, thresholds = (
        precision_recall_curve(actual, scores)
    )

    numerator = 2 * precision[:-1] * recall[:-1]
    denominator = precision[:-1] + recall[:-1]

    f1 = np.divide(
        numerator,
        denominator,
        out=np.zeros_like(numerator),
        where=denominator > 0
    )

    index = int(np.argmax(f1))

    return float(thresholds[index])


estimators = {
    "logistic_regression": LogisticRegression(
        class_weight="balanced",
        max_iter=500,
        random_state=RANDOM_STATE
    ),
    "random_forest": RandomForestClassifier(
        n_estimators=100,
        max_depth=12,
        min_samples_leaf=15,
        class_weight="balanced_subsample",
        random_state=RANDOM_STATE,
        n_jobs=1
    )
}

models = {}
comparison = []

print("\n=== TRAINING AND VALIDATION ===")

for name, estimator in estimators.items():

    model_start = time.perf_counter()

    print(f"\nTraining {name}...", flush=True)

    pipeline = Pipeline([
        ("preprocessing", make_preprocessor()),
        ("classifier", estimator)
    ])

    pipeline.fit(X_train, y_train)

    validation_scores = pipeline.predict_proba(
        X_val
    )[:, 1]

    threshold = choose_threshold(
        y_val,
        validation_scores
    )

    metrics = evaluate(
        y_val,
        validation_scores,
        threshold
    )

    models[name] = {
        "pipeline": pipeline,
        "threshold": threshold
    }

    result = {
        "model": name,
        "threshold": threshold,
        **metrics,
        "training_seconds": round(
            time.perf_counter() - model_start, 2
        )
    }

    comparison.append(result)

    print(json.dumps(result, indent=2))

comparison_df = pd.DataFrame(comparison)

comparison_df = comparison_df.sort_values(
    ["average_precision", "f1"],
    ascending=False
)

comparison_df.to_csv(
    REPORT_DIR / "delivery_model_comparison.csv",
    index=False
)

best_name = comparison_df.iloc[0]["model"]

selected = models[best_name]

pipeline = selected["pipeline"]
threshold = selected["threshold"]

print("\n=== SELECTED MODEL ===")
print(best_name)
print(f"Validation-selected threshold: {threshold:.4f}")

# The selected model and threshold are frozen.
# The test set is used for evaluation only.

print("\n=== INDEPENDENT TEST EVALUATION ===")

test_scores = pipeline.predict_proba(X_test)[:, 1]

test_predictions = (
    test_scores >= threshold
).astype(int)

test_metrics = evaluate(
    y_test,
    test_scores,
    threshold
)

print(json.dumps(test_metrics, indent=2))

baseline_scores = np.full(
    len(y_test),
    float(y_train.mean())
)

baseline_metrics = evaluate(
    y_test,
    baseline_scores,
    0.5
)

print("\n=== ALWAYS ON-TIME BASELINE ===")
print(json.dumps(baseline_metrics, indent=2))

print("\n=== CONFUSION MATRIX ===")

print(pd.DataFrame(
    [
        [
            test_metrics["true_negative"],
            test_metrics["false_positive"]
        ],
        [
            test_metrics["false_negative"],
            test_metrics["true_positive"]
        ]
    ],
    index=["Actual on time", "Actual late"],
    columns=["Predicted on time", "Predicted late"]
).to_string())

# Save historical holdout predictions.

predictions = test[
    ["order_id", "purchase_date", "customer_state"]
].copy()

predictions["actual_late"] = y_test.to_numpy()
predictions["risk_score"] = test_scores
predictions["predicted_late"] = test_predictions

predictions["risk_flag"] = np.where(
    test_predictions == 1,
    "Flagged risk",
    "Not flagged"
)

predictions.to_csv(
    REPORT_DIR / "delivery_test_predictions.csv",
    index=False
)

# ROC curve.

fpr, tpr, roc_thresholds = roc_curve(
    y_test, test_scores
)

pd.DataFrame({
    "false_positive_rate": fpr,
    "true_positive_rate": tpr,
    "threshold": roc_thresholds
}).to_csv(
    REPORT_DIR / "delivery_roc_curve.csv",
    index=False
)

# Precision-recall curve.

precision, recall, pr_thresholds = (
    precision_recall_curve(y_test, test_scores)
)

pd.DataFrame({
    "precision": precision,
    "recall": recall,
    "threshold": np.append(pr_thresholds, np.nan)
}).to_csv(
    REPORT_DIR / "delivery_pr_curve.csv",
    index=False
)

# Feature importance on a small holdout sample.

print("\n=== PERMUTATION FEATURE IMPORTANCE ===")

sample = test.sample(
    n=min(1500, len(test)),
    random_state=RANDOM_STATE
)

importance_available = False

if sample["target"].nunique() == 2:

    importance = permutation_importance(
        pipeline,
        sample[FEATURES],
        sample["target"],
        scoring="average_precision",
        n_repeats=2,
        random_state=RANDOM_STATE,
        n_jobs=1
    )

    importance_df = pd.DataFrame({
        "feature": FEATURES,
        "importance_mean": importance.importances_mean,
        "importance_std": importance.importances_std
    }).sort_values(
        "importance_mean",
        ascending=False
    )

    importance_df.to_csv(
        REPORT_DIR / "delivery_feature_importance.csv",
        index=False
    )

    print(
        importance_df.to_string(
            index=False,
            float_format=lambda x: f"{x:.5f}"
        )
    )

    importance_available = True

else:
    print("Feature importance sample lacks both classes.")

# Persist the complete model and preprocessing.

joblib.dump(
    {
        "model_name": best_name,
        "pipeline": pipeline,
        "features": FEATURES,
        "numeric_features": NUMERIC_FEATURES,
        "categorical_features": CATEGORICAL_FEATURES,
        "threshold": threshold,
        "random_state": RANDOM_STATE,
        "training_end": str(
            train["purchase_date"].max().date()
        )
    },
    MODEL_DIR / "delivery_risk_model.joblib",
    compress=3
)

metadata = {
    "executed_at": datetime.now(
        timezone.utc
    ).isoformat(),
    "selected_model": best_name,
    "selection_metric": "validation_average_precision",
    "threshold_selection_metric": "validation_f1",
    "classification_threshold": threshold,
    "source_modeling_records": len(data),
    "training_records": len(train),
    "validation_records": len(validation),
    "test_records": len(test),
    "excluded_buffer_or_immature_label_records": excluded,
    "features": FEATURES,
    "random_state": RANDOM_STATE,
    "test_metrics": test_metrics,
    "baseline_metrics": baseline_metrics,
    "test_late_class_rate": float(y_test.mean()),
    "feature_importance_available": importance_available,
    "limitations": [
        "Historical dataset from 2017-2018",
        "Evaluated only on delivered orders with known outcomes",
        "Canceled and unevaluable orders are excluded",
        "Purchase-time availability of historical product attributes is assumed",
        "Order item and estimated delivery information are assumed known at purchase",
        "Class-weighted model scores are not calibrated probabilities",
        "Threshold optimization does not include real business intervention costs",
        "Permutation importance is approximate and not causal",
        "Pre-boundary label maturity controls can introduce selection bias",
        "Model is an experimental portfolio model, not production approved"
    ],
    "execution_seconds": round(
        time.perf_counter() - start,
        2
    )
}

(REPORT_DIR / "delivery_model_metadata.json").write_text(
    json.dumps(metadata, indent=2),
    encoding="utf-8"
)

print("\n=== DELIVERY MODEL METADATA ===")
print(json.dumps(metadata, indent=2))

engine.dispose()

print("\nDELIVERY RISK MODEL COMPLETED SUCCESSFULLY.")
