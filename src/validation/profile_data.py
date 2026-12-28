from pathlib import Path
from datetime import datetime, timezone
import pandas as pd
import json
import time

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "raw"
REPORTS = ROOT / "reports"

REPORTS.mkdir(parents=True, exist_ok=True)

start = time.perf_counter()
summary = []
columns = []
numeric_stats = []

files = sorted(RAW.glob("*.csv"))

if not files:
    raise FileNotFoundError("No raw CSV files found.")

for file in files:
    print(f"\n{'=' * 65}")
    print(f"DATASET: {file.name}")
    print("=" * 65)

    df = pd.read_csv(file, low_memory=False)

    rows, cols = df.shape
    duplicates = int(df.duplicated().sum())
    missing = int(df.isna().sum().sum())
    memory = df.memory_usage(deep=True).sum() / 1024**2

    summary.append({
        "dataset": file.stem,
        "rows": rows,
        "columns": cols,
        "duplicate_rows": duplicates,
        "missing_cells": missing,
        "memory_mb": round(memory, 2)
    })

    print(f"Rows: {rows:,}")
    print(f"Columns: {cols}")
    print(f"Duplicate rows: {duplicates:,}")
    print(f"Missing cells: {missing:,}")
    print(f"Memory: {memory:.2f} MB")

    for col in df.columns:
        series = df[col]
        nulls = int(series.isna().sum())
        unique = int(series.nunique())

        columns.append({
            "dataset": file.stem,
            "column": col,
            "dtype": str(series.dtype),
            "missing_count": nulls,
            "missing_pct": round(
                nulls / max(rows, 1) * 100, 2
            ),
            "unique_count": unique,
            "unique_pct": round(
                unique / max(rows, 1) * 100, 2
            ),
            "potential_unique_key": (
                rows > 0 and nulls == 0 and unique == rows
            )
        })

        print(
            f"  {col}: {series.dtype} | "
            f"nulls={nulls:,} | unique={unique:,}"
        )

    for col in df.select_dtypes(include="number").columns:
        stats = df[col].describe().to_dict()

        numeric_stats.append({
            "dataset": file.stem,
            "column": col,
            **stats
        })

    del df

summary_df = pd.DataFrame(summary)
columns_df = pd.DataFrame(columns)
stats_df = pd.DataFrame(numeric_stats)

summary_df.to_csv(
    REPORTS / "dataset_summary.csv", index=False
)

columns_df.to_csv(
    REPORTS / "column_profile.csv", index=False
)

stats_df.to_csv(
    REPORTS / "numeric_statistics.csv", index=False
)

elapsed = time.perf_counter() - start

metadata = {
    "profiled_at": datetime.now(timezone.utc).isoformat(),
    "datasets": len(files),
    "total_rows": int(summary_df["rows"].sum()),
    "total_columns": int(summary_df["columns"].sum()),
    "total_duplicate_rows": int(
        summary_df["duplicate_rows"].sum()
    ),
    "total_missing_cells": int(
        summary_df["missing_cells"].sum()
    ),
    "execution_seconds": round(elapsed, 2)
}

(REPORTS / "profiling_metadata.json").write_text(
    json.dumps(metadata, indent=2),
    encoding="utf-8"
)

print("\n=== OVERALL DATASET SUMMARY ===")
print(summary_df.to_string(index=False))

print("\n=== PROFILING METADATA ===")
print(json.dumps(metadata, indent=2))

print("\nData profiling completed successfully.")
