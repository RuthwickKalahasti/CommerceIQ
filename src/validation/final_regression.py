from pathlib import Path
from datetime import datetime, timezone
from decimal import Decimal
from time import perf_counter
from sqlalchemy import text
import subprocess
import py_compile
import json
import sys

from src.database.connection import engine
from src.ai.retriever import KnowledgeRetriever

ROOT = Path(__file__).resolve().parents[2]
REPORT = ROOT / "reports" / "release"
REPORT.mkdir(parents=True, exist_ok=True)

results = []
started = perf_counter()


def check(name, function):

    begin = perf_counter()

    try:

        details = function()

        result = {
            "name": name,
            "passed": True,
            "details": details
        }

    except Exception as exc:

        result = {
            "name": name,
            "passed": False,
            "error_type": type(exc).__name__,
            "error": str(exc)
        }

    result["execution_seconds"] = round(
        perf_counter() - begin, 3
    )

    results.append(result)

    status = "PASS" if result["passed"] else "FAIL"

    print(
        f"[{status}] {name} "
        f"({result['execution_seconds']}s)",
        flush=True
    )

    if not result["passed"]:
        print(result.get("error"), flush=True)


def syntax_validation():

    files = []

    for directory in ["src", "dashboard", "scripts"]:

        files.extend(
            (ROOT / directory).rglob("*.py")
        )

    for path in files:

        py_compile.compile(
            str(path),
            doraise=True
        )

    return {
        "python_files_compiled": len(files)
    }


def dependency_health():

    process = subprocess.run(
        [sys.executable, "-m", "pip", "check"],
        capture_output=True,
        text=True,
        timeout=60
    )

    assert process.returncode == 0, process.stdout

    return process.stdout.strip()


def warehouse_integrity():

    expected = {
        "silver.customers": 99441,
        "silver.geolocation": 738332,
        "silver.order_items": 112650,
        "silver.payments": 103886,
        "silver.reviews": 99224,
        "silver.orders": 99441,
        "silver.products": 32951,
        "silver.sellers": 3095,
        "silver.category_translation": 71,
        "gold.dim_date": 800,
        "gold.dim_geography": 19023,
        "gold.dim_customer": 99441,
        "gold.dim_seller": 3095,
        "gold.dim_product": 32951,
        "gold.fact_orders": 99441,
        "gold.fact_order_items": 112650,
        "gold.fact_payments": 103886,
        "gold.fact_reviews": 99224
    }

    actual = {}

    with engine.connect() as conn:

        conn.execute(
            text("SET TRANSACTION READ ONLY")
        )

        available = {
            f"{row[0]}.{row[1]}"
            for row in conn.execute(text("""
                SELECT table_schema, table_name
                FROM information_schema.tables
                WHERE table_schema IN ('silver', 'gold')
            """))
        }

        # Resolve possible naming differences
        # in the silver translation table.
        if "silver.category_translation" not in available:

            candidates = [
                name for name in available
                if name.startswith("silver.")
                and "translation" in name
            ]

            if len(candidates) == 1:

                expected[candidates[0]] = expected.pop(
                    "silver.category_translation"
                )

        for table, count in expected.items():

            assert table in available, (
                f"Missing table: {table}"
            )

            value = conn.execute(
                text(f"SELECT COUNT(*) FROM {table}")
            ).scalar_one()

            actual[table] = value

            assert value == count, (
                f"{table}: expected {count}, got {value}"
            )

        conn.rollback()

    return actual


def view_integrity():

    with engine.connect() as conn:

        conn.execute(
            text("SET TRANSACTION READ ONLY")
        )

        counts = dict(
            conn.execute(text("""
                SELECT table_schema, COUNT(*)
                FROM information_schema.views
                WHERE table_schema IN (
                    'analytics', 'ai_mart'
                )
                GROUP BY table_schema
            """)).all()
        )

        assert counts.get("analytics") == 24, counts
        assert counts.get("ai_mart") == 19, counts

        conn.rollback()

    return counts


def business_metrics():

    with engine.connect() as conn:

        conn.execute(
            text("SET TRANSACTION READ ONLY")
        )

        row = conn.execute(text("""
            SELECT
                total_orders,
                delivered_orders,
                canceled_orders,
                delivered_gmv
            FROM ai_mart.v_executive_kpis
        """)).mappings().one()

        expected = {
            "total_orders": Decimal("99441"),
            "delivered_orders": Decimal("96478"),
            "canceled_orders": Decimal("625"),
            "delivered_gmv": Decimal("13221498.11")
        }

        for name, value in expected.items():

            assert Decimal(str(row[name])) == value, (
                f"{name}: {row[name]} != {value}"
            )

        conn.rollback()

    return dict(row)


def rag_retrieval():

    retriever = KnowledgeRetriever()

    sources = retriever.retrieve(
        "What does delivered GMV mean?",
        top_k=5
    )

    assert sources, "No relevant sources"

    assert any(
        "financial_metrics.md" in str(
            source.get("source", "")
        )
        for source in sources
    ), "Expected financial source not found"

    unknown = retriever.retrieve(
        "zzqxvplm nnnqqzzx",
        top_k=5
    )

    assert not unknown, (
        "Unknown vocabulary returned evidence"
    )

    return {
        "relevant_sources": len(sources),
        "unknown_vocabulary_sources": len(unknown)
    }


def no_evidence_route():

    from src.ai.assistant_graph import CommerceIQAssistant

    class LocalProvider:

        def generate_json(self, *args, **kwargs):

            return {
                "output": {
                    "intent": "knowledge",
                    "model_name": "none"
                },
                "usage": {},
                "model": "local-test-provider",
                "execution_seconds": 0
            }

    class EmptyKnowledgeMCP:

        def call_tool(self, name, arguments=None, **kwargs):

            assert name == "search_knowledge", (
                f"Unexpected tool: {name}"
            )

            return {
                "status": "success",
                "source_count": 0,
                "sources": []
            }

    assistant = CommerceIQAssistant(
        provider=LocalProvider(),
        mcp=EmptyKnowledgeMCP()
    )

    result = assistant.ask(
        "Explain an undocumented CommerceIQ metric."
    )

    assert result.get("status") == "no_evidence", {
        "status": result.get("status"),
        "answer": result.get("answer")
    }

    assert "execute" not in result.get("trace", [])

    return {
        "status": result.get("status"),
        "answer": result.get("answer"),
        "trace": result.get("trace"),
        "request_id": result.get("request_id")
    }


def artifacts():

    required = [
        "reports/data_quality_metadata.json",
        "reports/gold_warehouse_metadata.json",
        "reports/analytics_metadata.json",
        "reports/advanced_analytics_metadata.json",
        "reports/ml/forecast_metadata.json",
        "reports/ml/anomaly_metadata.json",
        "reports/ml/delivery_model_metadata.json",
        "reports/ml/delivery_test_predictions.csv",
        "reports/ai/ai_schema_catalog.json",
        "reports/ai/rag_metadata.json",
        "reports/ai/live_llm_evaluation_summary.json",
        "reports/ai/ai_monitoring_summary.json",
        "models/sales_forecast.joblib",
        "models/isolation_forest.joblib",
        "models/delivery_risk_model.joblib",
        "requirements.txt",
        "requirements-dev.txt",
        "requirements-lock-windows.txt",
        "compose.yaml"
    ]

    for name in required:

        path = ROOT / name

        assert path.is_file(), f"Missing: {name}"
        assert path.stat().st_size > 0, f"Empty: {name}"

    return {
        "verified_artifacts": len(required)
    }


def module_test(module, timeout=180):

    process = subprocess.run(
        [sys.executable, "-u", "-m", module],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout
    )

    output = process.stdout + "\n" + process.stderr

    log_path = REPORT / (
        module.split(".")[-1] + "_regression.txt"
    )

    log_path.write_text(
        output,
        encoding="utf-8"
    )

    assert process.returncode == 0, (
        f"{module} exited with "
        f"{process.returncode}\n"
        + output[-3000:]
    )

    return {
        "module": module,
        "return_code": process.returncode,
        "output_file": str(
            log_path.relative_to(ROOT)
        )
    }


print("\n=== COMMERCEIQ FINAL REGRESSION ===\n")

check("Python syntax validation", syntax_validation)
check("Dependency health", dependency_health)
check("Warehouse row counts", warehouse_integrity)
check("Analytics and AI view counts", view_integrity)
check("Executive business metrics", business_metrics)
check("RAG retrieval", rag_retrieval)
check("No-evidence response", no_evidence_route)
check("Required artifacts", artifacts)

check(
    "SQL guardrail regression",
    lambda: module_test(
        "src.ai.test_sql_guardrails"
    )
)

check(
    "Final security regression",
    lambda: module_test(
        "src.ai.test_final_security"
    )
)

check(
    "MCP protocol regression",
    lambda: module_test(
        "src.ai.test_mcp"
    )
)

check(
    "LangGraph orchestration regression",
    lambda: module_test(
        "src.ai.evaluate_orchestration",
        timeout=300
    )
)

passed = sum(
    result["passed"] for result in results
)

summary = {
    "executed_at": datetime.now(
        timezone.utc
    ).isoformat(),
    "total_checks": len(results),
    "passed": passed,
    "failed": len(results) - passed,
    "pass_rate_pct": round(
        passed / len(results) * 100, 2
    ),
    "execution_seconds": round(
        perf_counter() - started, 3
    ),
    "live_llm_calls": 0,
    "results": results
}

(REPORT / "final_regression.json").write_text(
    json.dumps(
        summary,
        indent=2,
        default=str
    ),
    encoding="utf-8"
)

print("\n=== FINAL REGRESSION SUMMARY ===")

print(json.dumps({
    key: value
    for key, value in summary.items()
    if key != "results"
}, indent=2))

print("\n=== FAILED CHECKS ===")

for result in results:

    if not result["passed"]:
        print(json.dumps(result, default=str))

print("\nFINAL REGRESSION FINISHED.")

sys.exit(0 if passed == len(results) else 1)
