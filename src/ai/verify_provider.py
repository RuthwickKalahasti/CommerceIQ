from pathlib import Path
from datetime import datetime, timezone
from decimal import Decimal
from typing import Literal
from pydantic import BaseModel, ConfigDict
from src.ai.provider import GeminiProvider
from src.ai.mcp_client import CommerceIQMCPClient
import json
import time

ROOT = Path(__file__).resolve().parents[2]


class AnalyticalPlan(BaseModel):

    model_config = ConfigDict(extra="forbid")

    intent: Literal["analytics"]
    view: Literal["ai_mart.v_executive_kpis"]
    sql: str


schema = {
    "type": "OBJECT",
    "properties": {
        "intent": {"type": "STRING", "enum": ["analytics"]},
        "view": {"type": "STRING", "enum": ["ai_mart.v_executive_kpis"]},
        "sql": {"type": "STRING"}
    },
    "required": ["intent", "view", "sql"]
}

start = time.perf_counter()

provider = GeminiProvider()
mcp = CommerceIQMCPClient()

catalog = mcp.call_tool(
    "get_schema",
    {"view_name": "v_executive_kpis"}
)

assert catalog["status"] == "success"

response = provider.generate_json(
    system_instruction=(
        "You are a historical business analytics SQL planner. "
        "Generate exactly one read-only PostgreSQL SELECT. "
        "Use only the provided approved view and columns. "
        "Never generate writes, joins or subqueries. "
        "Return structured JSON. The intent must be exactly analytics. The view must be exactly ai_mart.v_executive_kpis."
    ),
    prompt=json.dumps({
        "question": (
            "What are the total orders, delivered orders "
            "and delivered GMV?"
        ),
        "approved_schema": catalog
    }),
    schema=schema
)

print("\n=== RAW STRUCTURED OUTPUT ===")
print(json.dumps(response["output"], indent=2))

plan = AnalyticalPlan.model_validate(
    response["output"]
)

assert plan.intent == "analytics"
assert plan.view == "ai_mart.v_executive_kpis"

print("\n=== GENERATED ANALYTICAL PLAN ===")
print(plan.model_dump_json(indent=2))

result = mcp.call_tool(
    "execute_analytics_query",
    {"sql": plan.sql}
)

print("\n=== SECURE MCP EXECUTION ===")
print(json.dumps(result, indent=2, default=str))

assert result["status"] == "success"
assert len(result["rows"]) == 1

row = result["rows"][0]

assert Decimal(str(row["total_orders"])) == Decimal("99441")
assert Decimal(str(row["delivered_orders"])) == Decimal("96478")
assert Decimal(str(row["delivered_gmv"])) == Decimal("13221498.11")

metadata = {
    "executed_at": datetime.now(timezone.utc).isoformat(),
    "provider": "gemini",
    "interface": "REST",
    "model": response["model"],
    "structured_output_verified": True,
    "mcp_execution_verified": True,
    "business_metrics_verified": True,
    "generated_plan": plan.model_dump(),
    "verified_metrics": row,
    "usage": response["usage"],
    "execution_seconds": round(
        time.perf_counter() - start, 3
    )
}

(
    ROOT / "reports" / "ai"
    / "provider_verification.json"
).write_text(
    json.dumps(metadata, indent=2, default=str),
    encoding="utf-8"
)

print("\n=== PROVIDER VERIFICATION SUMMARY ===")
print(json.dumps(metadata, indent=2, default=str))

print("\n[PASS] Live structured LLM generation.")
print("[PASS] Pydantic validation.")
print("[PASS] Secure MCP SQL execution.")
print("[PASS] Verified business metrics.")

print("\nLLM INTEGRATION VERIFICATION PASSED.")
