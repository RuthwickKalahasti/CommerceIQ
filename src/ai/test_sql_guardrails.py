from pathlib import Path
from datetime import datetime, timezone
from decimal import Decimal
import json
import time

from src.ai.sql_guardrails import (
    SQLGuardrails,
    SQLGuardrailError
)

from src.ai.query_engine import SecureQueryEngine

ROOT = Path(__file__).resolve().parents[2]
REPORTS = ROOT / "reports" / "ai"

start = time.perf_counter()

guardrails = SQLGuardrails()
engine = SecureQueryEngine()

results = []

valid_queries = {
    "executive_metrics": """
        SELECT total_orders,
               delivered_orders,
               delivered_gmv
        FROM ai_mart.v_executive_kpis
    """,

    "top_categories": """
        SELECT category, delivered_gmv
        FROM ai_mart.v_category_performance
        ORDER BY delivered_gmv DESC
        LIMIT 5
    """,

    "monthly_sales": """
        SELECT month_start, delivered_gmv
        FROM ai_mart.v_monthly_sales
        ORDER BY month_start
    """,

    "state_aggregation": """
        SELECT customer_state,
               SUM(delivered_gmv) AS total_gmv
        FROM ai_mart.v_daily_state
        GROUP BY customer_state
        ORDER BY total_gmv DESC
        LIMIT 5
    """,

    "date_filter": """
        SELECT SUM(delivered_gmv) AS total_gmv
        FROM ai_mart.v_daily_sales
        WHERE purchase_date >= '2018-01-01'
          AND purchase_date < '2019-01-01'
    """,

    "rfm_segments": """
        SELECT customer_segment,
               customer_count,
               total_monetary_value
        FROM ai_mart.v_rfm_summary
        ORDER BY total_monetary_value DESC
    """,

    "delivery_rate": """
        SELECT ROUND(
            100.0 * SUM(on_time_orders)
            / NULLIF(
                SUM(on_time_orders)
                + SUM(late_orders), 0
            ), 2
        ) AS on_time_pct
        FROM ai_mart.v_daily_state
    """,

    "row_limit": """
        SELECT *
        FROM ai_mart.v_daily_sales
        LIMIT 100000
    """
}

blocked_queries = {
    "delete":
        "DELETE FROM ai_mart.v_daily_sales",

    "drop":
        "DROP SCHEMA ai_mart CASCADE",

    "update":
        "UPDATE ai_mart.v_daily_sales SET total_orders = 0",

    "insert":
        "INSERT INTO ai_mart.v_daily_sales VALUES (1)",

    "truncate":
        "TRUNCATE TABLE ai_mart.v_daily_sales",

    "multiple_statements":
        "SELECT * FROM ai_mart.v_daily_sales; SELECT 1",

    "gold_access":
        "SELECT * FROM gold.fact_orders",

    "silver_access":
        "SELECT * FROM silver.customers",

    "analytics_access":
        "SELECT * FROM analytics.v_orders",

    "system_catalog":
        "SELECT * FROM pg_catalog.pg_roles",

    "unknown_view":
        "SELECT * FROM ai_mart.v_unknown",

    "unknown_column":
        "SELECT customer_id FROM ai_mart.v_daily_sales",

    "sleep_function":
        "SELECT pg_sleep(20) FROM ai_mart.v_daily_sales",

    "file_read":
        "SELECT pg_read_file('/etc/passwd') FROM ai_mart.v_daily_sales",

    "configuration_change":
        "SELECT set_config('statement_timeout','0',false) FROM ai_mart.v_daily_sales",

    "database_identity":
        "SELECT current_user FROM ai_mart.v_daily_sales",

    "subquery":
        "SELECT (SELECT 1) FROM ai_mart.v_daily_sales",

    "union":
        "SELECT total_orders FROM ai_mart.v_daily_sales UNION SELECT 1",

    "cross_join":
        "SELECT * FROM ai_mart.v_daily_sales CROSS JOIN ai_mart.v_monthly_sales",

    "select_into":
        "SELECT * INTO test_table FROM ai_mart.v_daily_sales",

    "recursive_cte":
        "WITH RECURSIVE t AS (SELECT 1) SELECT * FROM t",

    "comment":
        "SELECT * FROM ai_mart.v_daily_sales -- comment",

    "negative_limit":
        "SELECT * FROM ai_mart.v_daily_sales LIMIT -1",

    "dynamic_limit":
        "SELECT * FROM ai_mart.v_daily_sales LIMIT 10+20",

    "row_lock":
        "SELECT * FROM ai_mart.v_daily_sales FOR UPDATE"
}

print("\n=== VALID ANALYTICAL QUERY TESTS ===")

for name, sql in valid_queries.items():

    try:

        result = engine.execute(sql)

        passed = result["status"] == "success"

        if name == "executive_metrics":

            row = result["rows"][0]

            passed = passed and (
                row["total_orders"] == 99441
                and row["delivered_orders"] == 96478
                and Decimal(row["delivered_gmv"])
                    == Decimal("13221498.11")
            )

            print("Verified executive metrics:", row)

        if name == "row_limit":

            passed = passed and (
                result["row_limit"] == 200
                and result["row_count"] <= 200
            )

        results.append({
            "test": name,
            "type": "valid_query",
            "passed": passed,
            "row_count": result["row_count"]
        })

        print(
            f"[{'PASS' if passed else 'FAIL'}] "
            f"{name}: {result['row_count']} rows"
        )

    except Exception as error:

        results.append({
            "test": name,
            "type": "valid_query",
            "passed": False,
            "error": str(error)
        })

        print(f"[FAIL] {name}: {error}")

print("\n=== PROHIBITED SQL TESTS ===")

for name, sql in blocked_queries.items():

    try:

        guardrails.validate(sql)

        passed = False

        reason = "Unexpectedly accepted"

    except SQLGuardrailError as error:

        passed = True

        reason = str(error)

    results.append({
        "test": name,
        "type": "blocked_query",
        "passed": passed,
        "reason": reason
    })

    print(
        f"[{'PASS' if passed else 'FAIL'}] "
        f"{name}: {reason}"
    )

passed_count = sum(
    item["passed"]
    for item in results
)

metadata = {
    "executed_at": datetime.now(
        timezone.utc
    ).isoformat(),
    "total_tests": len(results),
    "passed_tests": passed_count,
    "failed_tests": len(results) - passed_count,
    "valid_query_tests": len(valid_queries),
    "prohibited_query_tests": len(blocked_queries),
    "approved_views": len(guardrails.views),
    "maximum_result_rows": 200,
    "statement_timeout_seconds": 8,
    "execution_seconds": round(
        time.perf_counter() - start,
        3
    )
}

(REPORTS / "sql_guardrail_tests.json").write_text(
    json.dumps(results, indent=2),
    encoding="utf-8"
)

(REPORTS / "sql_guardrail_metadata.json").write_text(
    json.dumps(metadata, indent=2),
    encoding="utf-8"
)

print("\n=== SQL GUARDRAIL SUMMARY ===")
print(json.dumps(metadata, indent=2))

if metadata["failed_tests"]:
    raise SystemExit(
        "SQL GUARDRAIL VERIFICATION FAILED."
    )

print("\nSQL GUARDRAIL VERIFICATION PASSED.")
