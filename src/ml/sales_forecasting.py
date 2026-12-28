from pathlib import Path
from datetime import datetime, timezone
import json
import sys
import time
import warnings

import numpy as np
import pandas as pd
import joblib

from statsmodels.tsa.holtwinters import Holt
from sklearn.metrics import mean_absolute_error
from sklearn.metrics import mean_squared_error

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from src.database.connection import engine

REPORT_DIR = ROOT / "reports" / "ml"
MODEL_DIR = ROOT / "models"

REPORT_DIR.mkdir(parents=True, exist_ok=True)
MODEL_DIR.mkdir(parents=True, exist_ok=True)

start = time.perf_counter()

print("\n=== LOADING FORECASTING DATA ===")

data = pd.read_sql_query(
    """
    SELECT
        DATE_TRUNC('month', purchase_date)::date AS month,
        SUM(merchandise_value) AS delivered_gmv
    FROM gold.fact_orders
    WHERE is_delivered
      AND purchase_date >= '2017-01-01'
      AND purchase_date < '2018-09-01'
    GROUP BY 1
    ORDER BY 1
    """,
    engine
)

data["month"] = pd.to_datetime(data["month"])
data["delivered_gmv"] = data["delivered_gmv"].astype(float)

series = (
    data.set_index("month")["delivered_gmv"]
    .asfreq("MS")
)

if series.isna().any():
    raise RuntimeError("Missing monthly observations.")

if len(series) != 20:
    raise RuntimeError("Unexpected forecasting window.")

if not np.isfinite(series.to_numpy()).all():
    raise RuntimeError("Invalid forecasting values.")

train = series.iloc[:-6]
validation = series.iloc[-6:-3]
test = series.iloc[-3:]

print(f"Total observations: {len(series)}")
print(f"Training observations: {len(train)}")
print(f"Validation observations: {len(validation)}")
print(f"Test observations: {len(test)}")

print(f"Train: {train.index.min().date()} to {train.index.max().date()}")
print(f"Validation: {validation.index.min().date()} to {validation.index.max().date()}")
print(f"Test: {test.index.min().date()} to {test.index.max().date()}")

MODELS = [
    "naive",
    "moving_average_3",
    "holt_linear",
    "holt_damped"
]

def forecast_model(name, history, horizon):

    values = history.to_numpy(dtype=float)

    if name == "naive":
        prediction = np.repeat(values[-1], horizon)
        fitted = {
            "last_value": float(values[-1])
        }

    elif name == "moving_average_3":
        rolling_history = list(values)
        prediction = []

        for _ in range(horizon):
            value = float(
                np.mean(rolling_history[-3:])
            )
            prediction.append(value)
            rolling_history.append(value)

        fitted = {
            "last_three_values": values[-3:].tolist()
        }

    elif name in ("holt_linear", "holt_damped"):

        with warnings.catch_warnings(record=True) as captured:
            warnings.simplefilter("always")

            fitted = Holt(
                history,
                damped_trend=(name == "holt_damped"),
                initialization_method="estimated"
            ).fit(optimized=True)

            prediction = fitted.forecast(horizon)

        for warning in captured:
            print(f"[MODEL WARNING] {name}: {warning.message}")

        optimizer = getattr(fitted, "mle_retvals", None)

        if optimizer is not None:
            if optimizer.get("success", True) is False:
                raise RuntimeError(
                    f"{name} optimizer did not converge."
                )

    else:
        raise ValueError(f"Unknown model: {name}")

    prediction = np.maximum(
        np.asarray(prediction, dtype=float),
        0
    )

    if not np.isfinite(prediction).all():
        raise RuntimeError("Non-finite predictions.")

    return prediction, fitted


def evaluate(actual, predicted):

    actual = np.asarray(actual, dtype=float)
    predicted = np.asarray(predicted, dtype=float)

    errors = np.abs(actual - predicted)

    nonzero = actual != 0

    mape = (
        np.mean(
            errors[nonzero] /
            np.abs(actual[nonzero])
        ) * 100
        if nonzero.any()
        else None
    )

    denominator = np.abs(actual).sum()

    wape = (
        errors.sum() / denominator * 100
        if denominator > 0
        else None
    )

    return {
        "mae": float(
            mean_absolute_error(actual, predicted)
        ),
        "rmse": float(
            np.sqrt(
                mean_squared_error(actual, predicted)
            )
        ),
        "mape_pct": (
            float(mape) if mape is not None else None
        ),
        "wape_pct": (
            float(wape) if wape is not None else None
        )
    }


print("\n=== VALIDATION MODEL COMPARISON ===")

results = []
validation_predictions = pd.DataFrame({
    "month": validation.index,
    "actual_gmv": validation.to_numpy()
})

for name in MODELS:

    try:
        predicted, _ = forecast_model(
            name,
            train,
            len(validation)
        )

        metrics = evaluate(validation, predicted)

        results.append({
            "model": name,
            "status": "success",
            **metrics
        })

        validation_predictions[name] = predicted

        print(
            f"[PASS] {name}: "
            f"MAE={metrics['mae']:,.2f}, "
            f"RMSE={metrics['rmse']:,.2f}, "
            f"MAPE={metrics['mape_pct']:.2f}%"
        )

    except Exception as exc:

        results.append({
            "model": name,
            "status": "failed",
            "error": str(exc)
        })

        print(f"[FAIL] {name}: {exc}")

comparison = pd.DataFrame(results)

successful = comparison[
    comparison["status"] == "success"
].copy()

if successful.empty:
    raise RuntimeError("All forecasting models failed.")

successful = successful.sort_values("mae")

best_model = successful.iloc[0]["model"]

print(f"\nSelected model: {best_model}")

comparison.to_csv(
    REPORT_DIR / "forecast_model_comparison.csv",
    index=False
)

validation_predictions.to_csv(
    REPORT_DIR / "forecast_validation_predictions.csv",
    index=False
)

print("\n=== INDEPENDENT TEST EVALUATION ===")

train_validation = pd.concat([
    train,
    validation
])

test_prediction, _ = forecast_model(
    best_model,
    train_validation,
    len(test)
)

test_metrics = evaluate(
    test,
    test_prediction
)

baseline_prediction, _ = forecast_model(
    "naive",
    train_validation,
    len(test)
)

baseline_metrics = evaluate(
    test,
    baseline_prediction
)

test_results = pd.DataFrame({
    "month": test.index,
    "actual_gmv": test.to_numpy(),
    "predicted_gmv": test_prediction,
    "naive_baseline_gmv": baseline_prediction
})

test_results["absolute_error"] = np.abs(
    test_results["actual_gmv"] -
    test_results["predicted_gmv"]
)

print(test_results.to_string(index=False, float_format=lambda x: f'{x:.2f}'))

print("\nSelected model test metrics:")
print(json.dumps(test_metrics, indent=2))

print("\nNaive baseline test metrics:")
print(json.dumps(baseline_metrics, indent=2))

test_results.to_csv(
    REPORT_DIR / "forecast_test_predictions.csv",
    index=False
)

print("\n=== HISTORICAL FORECAST GENERATION ===")

future_prediction, final_model = forecast_model(
    best_model,
    series,
    3
)

future_dates = pd.date_range(
    start=series.index[-1] + pd.offsets.MonthBegin(1),
    periods=3,
    freq="MS"
)

future = pd.DataFrame({
    "month": future_dates,
    "forecast_gmv": future_prediction,
    "model": best_model
})

print(future.to_string(index=False, float_format=lambda x: f'{x:.2f}'))

future.to_csv(
    REPORT_DIR / "sales_forecast.csv",
    index=False
)

data.to_csv(
    REPORT_DIR / "forecast_historical_data.csv",
    index=False
)

joblib.dump(
    {
        "model_name": best_model,
        "model": final_model,
        "training_end": str(series.index[-1].date()),
        "target": "delivered_gmv",
        "frequency": "MS"
    },
    MODEL_DIR / "sales_forecast.joblib"
)

baseline_mae = baseline_metrics["mae"]

improvement = (
    (baseline_mae - test_metrics["mae"]) /
    baseline_mae * 100
    if baseline_mae > 0
    else None
)

metadata = {
    "executed_at": datetime.now(timezone.utc).isoformat(),
    "target": "monthly_delivered_gmv_brl",
    "selected_model": best_model,
    "selection_metric": "validation_mae",
    "training_observations": len(train),
    "validation_observations": len(validation),
    "test_observations": len(test),
    "final_training_observations": len(series),
    "training_start": str(series.index[0].date()),
    "training_end": str(series.index[-1].date()),
    "forecast_horizon_months": 3,
    "test_metrics": test_metrics,
    "baseline_test_metrics": baseline_metrics,
    "test_mae_improvement_vs_baseline_pct": improvement,
    "limitations": [
        "Only 20 monthly observations",
        "Only three independent test months",
        "Historical forecast, not current market prediction",
        "No annual seasonal model due to limited history",
        "No external economic or promotional variables",
        "Delivered GMV is not net revenue or profit"
    ],
    "execution_seconds": round(
        time.perf_counter() - start, 2
    )
}

with open(
    REPORT_DIR / "forecast_metadata.json",
    "w",
    encoding="utf-8"
) as file:
    json.dump(metadata, file, indent=2)

print("\n=== FORECAST METADATA ===")
print(json.dumps(metadata, indent=2))

engine.dispose()

print("\nSALES FORECASTING COMPLETED SUCCESSFULLY.")
