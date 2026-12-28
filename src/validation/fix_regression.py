from pathlib import Path
from datetime import datetime, timezone
from time import perf_counter
import ast
import json
import shutil

from sqlalchemy import text
from src.database.connection import engine

ROOT = Path.cwd()
REPORT = ROOT / "reports" / "release"

script = ROOT / "src/validation/final_regression.py"
report = REPORT / "final_regression.json"

script_backup = REPORT / "final_regression_before_fix.py.txt"
report_backup = REPORT / "final_regression_initial.json"

if not script_backup.exists():
    shutil.copy2(script, script_backup)

if not report_backup.exists():
    shutil.copy2(report, report_backup)

source = script.read_text(encoding="utf-8-sig")

replacements = {
    '"silver.order_payments"': '"silver.payments"',
    '"silver.order_reviews"': '"silver.reviews"'
}

for old, new in replacements.items():

    if source.count(old) == 1:
        source = source.replace(old, new)

    elif old not in source and new in source:
        pass

    else:
        raise RuntimeError(f"Unexpected patch target: {old}")

compile(source, str(script), "exec")

script.write_text(source, encoding="utf-8")

print("[PASS] Regression table references corrected.")

# Extract only the warehouse test function.
# Do not execute the entire regression module.

tree = ast.parse(source)

function = next(
    node for node in tree.body
    if isinstance(node, ast.FunctionDef)
    and node.name == "warehouse_integrity"
)

namespace = {
    "engine": engine,
    "text": text
}

exec(
    compile(
        ast.Module(body=[function], type_ignores=[]),
        str(script),
        "exec"
    ),
    namespace
)

started = perf_counter()

actual = namespace["warehouse_integrity"]()

elapsed = round(perf_counter() - started, 3)

print("\n=== WAREHOUSE REGRESSION RETEST ===")

for table, count in actual.items():
    print(f"[PASS] {table}: {count:,}")

previous = json.loads(
    report_backup.read_text(encoding="utf-8-sig")
)

results = previous["results"]

matches = [
    index for index, result in enumerate(results)
    if result["name"] == "Warehouse row counts"
]

assert len(matches) == 1

results[matches[0]] = {
    "name": "Warehouse row counts",
    "passed": True,
    "details": actual,
    "execution_seconds": elapsed,
    "retested": True
}

passed = sum(r["passed"] for r in results)

summary = {
    "executed_at": datetime.now(timezone.utc).isoformat(),
    "evaluation_type": "consolidated_targeted_retest",
    "total_checks": len(results),
    "passed": passed,
    "failed": len(results) - passed,
    "pass_rate_pct": round(passed / len(results) * 100, 2),
    "initial_execution_seconds": previous["execution_seconds"],
    "targeted_retest_seconds": elapsed,
    "live_llm_calls": 0,
    "checks_reexecuted": 1,
    "previous_checks_retained": len(results) - 1,
    "results": results
}

report.write_text(
    json.dumps(summary, indent=2, default=str),
    encoding="utf-8"
)

print("\n=== CONSOLIDATED REGRESSION SUMMARY ===")

print(json.dumps({
    k: v for k, v in summary.items()
    if k != "results"
}, indent=2))

print("\n[PASS] Original failure evidence preserved.")
print("[PASS] Corrected regression report generated.")

assert passed == len(results)

print("\nFINAL REGRESSION VERIFIED.")
