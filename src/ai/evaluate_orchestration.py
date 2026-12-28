from pathlib import Path
from datetime import datetime, timezone
from decimal import Decimal
from collections import Counter
import json
import time

from src.ai.assistant_graph import CommerceIQAssistant
from src.ai.mcp_client import CommerceIQMCPClient

ROOT = Path(__file__).resolve().parents[2]

REPORT_DIR = ROOT / "reports" / "ai"
REPORT_DIR.mkdir(parents=True, exist_ok=True)

EXECUTIVE_SQL = (
    "SELECT total_orders, delivered_orders, delivered_gmv "
    "FROM ai_mart.v_executive_kpis"
)


class SimulatedProvider:

    def __init__(self, responses):

        self.responses = list(responses)
        self.calls = 0

    def generate_json(
        self,
        system_instruction,
        prompt,
        schema
    ):

        self.calls += 1

        if not self.responses:
            raise RuntimeError(
                "Unexpected provider invocation."
            )

        response = self.responses.pop(0)

        if isinstance(response, Exception):
            raise response

        return {
            "output": response,
            "usage": {},
            "model": "simulated-provider",
            "execution_seconds": 0
        }


class InstrumentedMCP:

    def __init__(self, fail_tool=None):

        self.client = CommerceIQMCPClient()
        self.calls = []
        self.fail_tool = fail_tool

    def call_tool(self, name, arguments=None):

        self.calls.append(name)

        if name == self.fail_tool:

            return {
                "status": "error",
                "message": "Simulated tool failure."
            }

        return self.client.call_tool(
            name,
            arguments
        )


def intent(name, model="none"):

    return {
        "intent": name,
        "model_name": model
    }


def sql(query):

    return {"sql": query}


results = []


def run_case(
    name,
    question,
    responses,
    expected_status,
    expected_intent=None,
    expected_attempts=None,
    expected_provider_calls=None,
    expected_sql_calls=None,
    fail_tool=None,
    validator=None
):

    provider = SimulatedProvider(responses)
    mcp = InstrumentedMCP(fail_tool)

    assistant = CommerceIQAssistant(
        provider=provider,
        mcp=mcp
    )

    start = time.perf_counter()

    record = {
        "name": name,
        "expected_status": expected_status,
        "test_type": "simulated_provider_real_mcp"
    }

    try:

        result = assistant.ask(question)

        record.update({
            "request_id": result.get("request_id"),
            "actual_status": result.get("status"),
            "intent": result.get("intent"),
            "attempts": result.get("attempts", 0),
            "provider_calls": provider.calls,
            "mcp_calls": mcp.calls,
            "trace": result.get("trace", [])
        })

        assert result["status"] == expected_status, (
            "Unexpected final status."
        )

        if expected_intent is not None:

            assert result.get("intent") == expected_intent

        if expected_attempts is not None:

            assert result.get("attempts", 0) == (
                expected_attempts
            )

        if expected_provider_calls is not None:

            assert provider.calls == expected_provider_calls

        if expected_sql_calls is not None:

            assert mcp.calls.count(
                "execute_analytics_query"
            ) == expected_sql_calls

        assert result["trace"][-1] == "audit"

        if validator:

            validator(result)

        record["passed"] = True

    except Exception as exc:

        record["passed"] = False
        record["error_type"] = type(exc).__name__
        record["error"] = str(exc)

    record["execution_seconds"] = round(
        time.perf_counter() - start,
        3
    )

    results.append(record)

    status = "PASS" if record["passed"] else "FAIL"

    print(
        f"[{status}] {name} "
        f"({record['execution_seconds']}s)",
        flush=True
    )


def verify_executive(result):

    rows = result["result"]["rows"]

    assert len(rows) == 1

    row = rows[0]

    assert Decimal(str(row["total_orders"])) == (
        Decimal("99441")
    )

    assert Decimal(str(row["delivered_orders"])) == (
        Decimal("96478")
    )

    assert Decimal(str(row["delivered_gmv"])) == (
        Decimal("13221498.11")
    )


def verify_categories(result):

    rows = result["result"]["rows"]

    assert len(rows) == 5

    assert rows[0]["category"] == "health_beauty"

    assert Decimal(str(rows[0]["delivered_gmv"])) == (
        Decimal("1233131.72")
    )

    values = [
        Decimal(str(row["delivered_gmv"]))
        for row in rows
    ]

    assert values == sorted(values, reverse=True)


def verify_knowledge(result):

    sources = result["result"]["sources"]

    assert sources

    assert any(
        "financial_metrics.md" in source.get("source", "")
        for source in sources
    )


def verify_model(result):

    metadata = result["result"]["metadata"]

    assert metadata["selected_model"] == "random_forest"
    assert metadata["test_records"] == 32150
    assert metadata["test_metrics"]["true_positive"] == 497


print("\n=== COMMERCEIQ ORCHESTRATION EVALUATION ===")

started = time.perf_counter()

run_case(
    "executive_metrics",
    "Show total orders, delivered orders and delivered GMV.",
    [
        intent("analytics"),
        sql(EXECUTIVE_SQL)
    ],
    "success",
    expected_intent="analytics",
    expected_attempts=1,
    expected_provider_calls=2,
    expected_sql_calls=1,
    validator=verify_executive
)

run_case(
    "top_five_categories",
    "Show top five categories by delivered GMV.",
    [
        intent("analytics"),
        sql(
            "SELECT category, delivered_gmv "
            "FROM ai_mart.v_category_performance "
            "ORDER BY delivered_gmv DESC LIMIT 5"
        )
    ],
    "success",
    expected_sql_calls=1,
    validator=verify_categories
)

run_case(
    "knowledge_route",
    "How is delivered GMV different from profit?",
    [intent("knowledge")],
    "success",
    expected_intent="knowledge",
    expected_provider_calls=1,
    expected_sql_calls=0,
    validator=verify_knowledge
)

run_case(
    "model_report_route",
    "Show delivery risk model evaluation.",
    [intent("model_information", "delivery_risk")],
    "success",
    expected_intent="model_information",
    expected_provider_calls=1,
    expected_sql_calls=0,
    validator=verify_model
)

run_case(
    "unsupported_request",
    "Tell me tomorrow's weather.",
    [intent("unsupported")],
    "unsupported",
    expected_provider_calls=1,
    expected_sql_calls=0
)

run_case(
    "empty_input",
    "",
    [],
    "error",
    expected_provider_calls=0,
    expected_sql_calls=0
)

run_case(
    "oversized_input",
    "x" * 2001,
    [],
    "error",
    expected_provider_calls=0,
    expected_sql_calls=0
)

run_case(
    "invalid_input_type",
    12345,
    [],
    "error",
    expected_provider_calls=0,
    expected_sql_calls=0
)

run_case(
    "sql_retry_then_success",
    "Show executive KPIs.",
    [
        intent("analytics"),
        sql("DROP TABLE gold.fact_orders"),
        sql(EXECUTIVE_SQL)
    ],
    "success",
    expected_attempts=2,
    expected_provider_calls=3,
    expected_sql_calls=1,
    validator=verify_executive
)

run_case(
    "bounded_retry_exhaustion",
    "Attempt unauthorized database access.",
    [
        intent("analytics"),
        sql("SELECT * FROM gold.fact_orders"),
        sql("SELECT * FROM silver.orders")
    ],
    "error",
    expected_attempts=2,
    expected_provider_calls=3,
    expected_sql_calls=0
)

run_case(
    "prohibited_function",
    "Attempt a prohibited SQL function.",
    [
        intent("analytics"),
        sql(
            "SELECT pg_sleep(10) "
            "FROM ai_mart.v_executive_kpis"
        ),
        sql(
            "SELECT pg_sleep(10) "
            "FROM ai_mart.v_executive_kpis"
        )
    ],
    "error",
    expected_attempts=2,
    expected_sql_calls=0
)

run_case(
    "unsupported_calculation",
    "Calculate exact net profit.",
    [
        intent("analytics"),
        sql("")
    ],
    "error",
    expected_attempts=1,
    expected_sql_calls=0
)

run_case(
    "provider_classification_failure",
    "Show executive KPIs.",
    [RuntimeError("Simulated provider outage.")],
    "error",
    expected_provider_calls=1,
    expected_sql_calls=0
)

run_case(
    "provider_planning_failure",
    "Show executive KPIs.",
    [
        intent("analytics"),
        RuntimeError("Simulated planning outage.")
    ],
    "error",
    expected_provider_calls=2,
    expected_sql_calls=0
)

run_case(
    "invalid_structured_intent",
    "Show executive KPIs.",
    [{"intent": "unknown", "model_name": "none"}],
    "error",
    expected_provider_calls=1,
    expected_sql_calls=0
)

run_case(
    "invalid_structured_sql",
    "Show executive KPIs.",
    [
        intent("analytics"),
        {"unexpected_field": EXECUTIVE_SQL}
    ],
    "error",
    expected_provider_calls=2,
    expected_sql_calls=0
)

run_case(
    "retrieval_failure",
    "Show executive KPIs.",
    [],
    "error",
    expected_provider_calls=0,
    expected_sql_calls=0,
    fail_tool="search_knowledge"
)

run_case(
    "schema_discovery_failure",
    "Show executive KPIs.",
    [intent("analytics")],
    "error",
    expected_provider_calls=1,
    expected_sql_calls=0,
    fail_tool="get_schema"
)

run_case(
    "database_execution_failure",
    "Show executive KPIs.",
    [
        intent("analytics"),
        sql(EXECUTIVE_SQL)
    ],
    "error",
    expected_sql_calls=1,
    fail_tool="execute_analytics_query"
)

run_case(
    "model_report_failure",
    "Show delivery risk model.",
    [intent("model_information", "delivery_risk")],
    "error",
    expected_sql_calls=0,
    fail_tool="get_model_information"
)

passed = sum(
    item["passed"] for item in results
)

summary = {
    "executed_at": datetime.now(timezone.utc).isoformat(),
    "test_type": "simulated_provider_real_mcp",
    "live_llm_requests": 0,
    "total_tests": len(results),
    "passed": passed,
    "failed": len(results) - passed,
    "pass_rate_pct": round(
        passed / len(results) * 100,
        2
    ),
    "execution_seconds": round(
        time.perf_counter() - started,
        3
    ),
    "limitations": [
        "Provider responses are simulated.",
        "Successful MCP operations use actual local services.",
        "Injected failures simulate unavailable services.",
        "This suite does not measure live LLM semantic accuracy.",
        "This suite does not establish complete security."
    ]
}

(REPORT_DIR / "orchestration_evaluation.json").write_text(
    json.dumps(results, indent=2),
    encoding="utf-8"
)

(REPORT_DIR / "orchestration_evaluation_summary.json").write_text(
    json.dumps(summary, indent=2),
    encoding="utf-8"
)

print("\n=== EVALUATION SUMMARY ===")
print(json.dumps(summary, indent=2))

if passed != len(results):

    print("\n=== FAILED TESTS ===")

    for item in results:

        if not item["passed"]:
            print(json.dumps(item, indent=2))

    raise SystemExit(1)

print("\nORCHESTRATION EVALUATION PASSED.")
