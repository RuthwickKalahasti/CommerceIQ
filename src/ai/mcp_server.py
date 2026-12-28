from pathlib import Path
import json
import logging

from mcp.server.mcpserver import MCPServer

from src.ai.retriever import KnowledgeRetriever
from src.ai.query_engine import SecureQueryEngine
from src.ai.sql_guardrails import SQLGuardrailError

ROOT = Path(__file__).resolve().parents[2]

logging.basicConfig(
    level=logging.WARNING
)

server = MCPServer(
    name="CommerceIQ",
    version="1.0.0",
    instructions=(
        "Historical e-commerce and logistics analytics. "
        "Use approved aggregate views only. "
        "Never invent business metrics. "
        "All monetary values are BRL."
    )
)

retriever = KnowledgeRetriever()
query_engine = SecureQueryEngine()

CATALOG = ROOT / "reports" / "ai" / "ai_schema_catalog.json"

MODEL_REPORTS = {
    "forecasting": "forecast_metadata.json",
    "anomaly_detection": "anomaly_metadata.json",
    "delivery_risk": "delivery_model_metadata.json"
}


@server.tool(
    description=(
        "Return approved analytical views and column types. "
        "Use this before constructing SQL queries."
    )
)
def get_schema(view_name: str = "") -> dict:

    catalog = json.loads(
        CATALOG.read_text(encoding="utf-8")
    )

    if not view_name.strip():

        return {
            "status": "success",
            "catalog": catalog
        }

    view_name = view_name.strip().lower()

    if not view_name.startswith("ai_mart."):
        view_name = f"ai_mart.{view_name}"

    if view_name not in catalog["views"]:

        return {
            "status": "error",
            "message": "Unknown approved view."
        }

    return {
        "status": "success",
        "view": view_name,
        "columns": catalog["views"][view_name]
    }


@server.tool(
    description=(
        "Retrieve relevant business definitions, KPI rules, "
        "methodology and analytical limitations."
    )
)
def search_knowledge(
    question: str,
    top_k: int = 5
) -> dict:

    try:

        results = retriever.retrieve(
            question,
            top_k=top_k
        )

        return {
            "status": "success",
            "source_count": len(results),
            "sources": results
        }

    except (ValueError, TypeError):

        return {
            "status": "error",
            "message": "Invalid retrieval request."
        }


@server.tool(
    description=(
        "Execute one validated read-only SELECT query "
        "against an approved ai_mart view. "
        "Maximum 200 result rows and eight-second timeout. "
        "Joins, subqueries and write operations are prohibited."
    )
)
def execute_analytics_query(sql: str) -> dict:

    try:

        return query_engine.execute(sql)

    except SQLGuardrailError as error:

        return {
            "status": "rejected",
            "message": str(error)
        }

    except Exception:

        return {
            "status": "error",
            "message": "Analytical query execution failed."
        }


@server.tool(
    description=(
        "Return verified historical machine learning "
        "evaluation metrics and limitations. "
        "Supported names: forecasting, anomaly_detection, "
        "delivery_risk."
    )
)
def get_model_information(model_name: str) -> dict:

    model_name = model_name.strip().lower()

    if model_name not in MODEL_REPORTS:

        return {
            "status": "error",
            "message": "Unknown model.",
            "available_models": list(MODEL_REPORTS)
        }

    path = (
        ROOT / "reports" / "ml"
        / MODEL_REPORTS[model_name]
    )

    if not path.exists():

        return {
            "status": "error",
            "message": "Model report unavailable."
        }

    metadata = json.loads(
        path.read_text(encoding="utf-8")
    )

    return {
        "status": "success",
        "model": model_name,
        "metadata": metadata
    }


@server.resource(
    "commerceiq://knowledge/business-overview"
)
def business_overview() -> str:

    return (
        ROOT / "docs" / "knowledge_base"
        / "business_overview.md"
    ).read_text(encoding="utf-8")


@server.prompt(
    description="Prepare a historical executive business summary."
)
def executive_summary() -> str:

    return (
        "Use execute_analytics_query to retrieve "
        "executive KPIs from ai_mart.v_executive_kpis. "
        "Use search_knowledge for financial definitions. "
        "Summarize verified historical business performance, "
        "operational risks and limitations. "
        "Distinguish delivered GMV from revenue and profit. "
        "Do not invent current business results."
    )


if __name__ == "__main__":

    server.run(transport="stdio")
