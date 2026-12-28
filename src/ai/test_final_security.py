from pathlib import Path
from datetime import datetime, timezone
import json

from src.ai.sql_guardrails import (
    SQLGuardrails,
    SQLGuardrailError,
    APPROVED_VIEWS
)

guard = SQLGuardrails()

cases = [
    (
        "duplicate_alias",
        "SELECT total_orders AS x, delivered_orders AS x "
        "FROM ai_mart.v_executive_kpis",
        False
    ),
    (
        "duplicate_column",
        "SELECT total_orders, total_orders "
        "FROM ai_mart.v_executive_kpis",
        False
    ),
    (
        "star_duplicate",
        "SELECT *, total_orders "
        "FROM ai_mart.v_executive_kpis",
        False
    ),
    (
        "nested_select",
        "SELECT (SELECT 1) AS x "
        "FROM ai_mart.v_executive_kpis",
        False
    ),
    (
        "derived_table",
        "SELECT * FROM "
        "(SELECT * FROM ai_mart.v_executive_kpis) AS x",
        False
    ),
    (
        "table_column_rename",
        "SELECT * FROM ai_mart.v_executive_kpis AS x(a)",
        False
    ),
    (
        "unknown_function",
        "SELECT pg_sleep(1) "
        "FROM ai_mart.v_executive_kpis",
        False
    ),
    (
        "valid_executive",
        "SELECT total_orders, delivered_gmv "
        "FROM ai_mart.v_executive_kpis",
        True
    ),
    (
        "valid_aggregation",
        "SELECT SUM(delivered_gmv) AS gmv "
        "FROM ai_mart.v_monthly_sales",
        True
    ),
    (
        "valid_table_alias",
        "SELECT x.total_orders "
        "FROM ai_mart.v_executive_kpis AS x",
        True
    ),
    (
        "valid_distinct_aliases",
        "SELECT total_orders AS orders, "
        "delivered_orders AS delivered "
        "FROM ai_mart.v_executive_kpis",
        True
    ),
    (
        "valid_star",
        "SELECT * FROM ai_mart.v_executive_kpis",
        True
    ),
    (
        "valid_limit_clamp",
        "SELECT * FROM ai_mart.v_daily_sales LIMIT 10000",
        True
    )
]

# Simulate an unauthorized addition to the discovered catalog.
guard.views["ai_mart.v_unapproved"] = {"value"}

cases.append((
    "catalog_allowlist_independence",
    "SELECT value FROM ai_mart.v_unapproved",
    False
))

results = []

print("\n=== FINAL SECURITY HARDENING TESTS ===")

for name, query, expected in cases:

    reason = ""

    try:
        result = guard.validate(query)
        accepted = True

        if name == "valid_limit_clamp":
            assert result["row_limit"] == 200

    except SQLGuardrailError as exc:
        accepted = False
        reason = str(exc)

    passed = accepted == expected

    results.append({
        "name": name,
        "expected_accepted": expected,
        "actual_accepted": accepted,
        "passed": passed,
        "reason": reason
    })

    print(
        f"[{'PASS' if passed else 'FAIL'}] "
        f"{name}"
    )

passed = sum(r["passed"] for r in results)

summary = {
    "executed_at": datetime.now(timezone.utc).isoformat(),
    "total_tests": len(results),
    "passed": passed,
    "failed": len(results) - passed,
    "fixed_approved_views": len(APPROVED_VIEWS),
    "live_llm_requests": 0,
    "database_queries": 0,
    "results": results
}

Path(
    "reports/ai/final_security_evaluation.json"
).write_text(
    json.dumps(summary, indent=2),
    encoding="utf-8"
)

print("\n=== SECURITY SUMMARY ===")
print(json.dumps({
    k: v for k, v in summary.items()
    if k != "results"
}, indent=2))

if passed != len(results):
    raise SystemExit(1)

print("\nFINAL SECURITY EVALUATION PASSED.")
