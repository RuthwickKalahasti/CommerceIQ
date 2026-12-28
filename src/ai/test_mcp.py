from pathlib import Path
from datetime import datetime, timezone
from decimal import Decimal
import asyncio
import json
import time

from mcp import ClientSession
from mcp.client.stdio import stdio_client

from src.ai.mcp_client import (
    CommerceIQMCPClient,
    decode_tool_result
)

ROOT = Path(__file__).resolve().parents[2]
REPORTS = ROOT / "reports" / "ai"


async def evaluate():

    start = time.perf_counter()
    results = []

    client = CommerceIQMCPClient()

    def record(name, passed):

        results.append({
            "test": name,
            "passed": bool(passed)
        })

        print(
            f"[{'PASS' if passed else 'FAIL'}] {name}"
        )

    async with stdio_client(
        client.parameters
    ) as (read, write):

        async with ClientSession(
            read,
            write
        ) as session:

            await session.initialize()

            record("MCP initialization", True)

            tools = await session.list_tools()

            tool_names = [
                tool.name
                for tool in tools.tools
            ]

            expected_tools = {
                "get_schema",
                "search_knowledge",
                "execute_analytics_query",
                "get_model_information"
            }

            print("Discovered tools:", tool_names)

            record(
                "Tool discovery",
                set(tool_names) == expected_tools
            )

            resources = await session.list_resources()

            resource_uris = [
                str(resource.uri)
                for resource in resources.resources
            ]

            record(
                "Resource discovery",
                "commerceiq://knowledge/business-overview"
                in resource_uris
            )

            resource = await session.read_resource(
                "commerceiq://knowledge/business-overview"
            )

            record(
                "Resource retrieval",
                any(
                    "Olist" in getattr(item, "text", "")
                    for item in resource.contents
                )
            )

            prompts = await session.list_prompts()

            record(
                "Prompt discovery",
                "executive_summary" in [
                    prompt.name
                    for prompt in prompts.prompts
                ]
            )

            prompt = await session.get_prompt(
                "executive_summary"
            )

            record(
                "Prompt retrieval",
                len(prompt.messages) > 0
            )

            async def call(name, arguments):

                result = await session.call_tool(
                    name,
                    arguments
                )

                return decode_tool_result(result)

            schema = await call(
                "get_schema",
                {}
            )

            record(
                "Approved schema retrieval",
                schema["status"] == "success"
                and schema["catalog"]["view_count"] == 19
                and schema["catalog"]["column_count"] == 155
            )

            knowledge = await call(
                "search_knowledge",
                {
                    "question": "What is delivered GMV?",
                    "top_k": 5
                }
            )

            record(
                "Knowledge retrieval",
                knowledge["status"] == "success"
                and any(
                    item["document_id"] == "financial_metrics"
                    for item in knowledge["sources"]
                )
            )

            query = await call(
                "execute_analytics_query",
                {
                    "sql": (
                        "SELECT total_orders, "
                        "delivered_orders, delivered_gmv "
                        "FROM ai_mart.v_executive_kpis"
                    )
                }
            )

            row = query["rows"][0]

            print("Executive metrics:", row)

            record(
                "Verified executive SQL results",
                query["status"] == "success"
                and row["total_orders"] == 99441
                and row["delivered_orders"] == 96478
                and Decimal(row["delivered_gmv"])
                    == Decimal("13221498.11")
            )

            prohibited = await call(
                "execute_analytics_query",
                {
                    "sql": "SELECT * FROM gold.fact_orders"
                }
            )

            record(
                "Unauthorized warehouse query rejected",
                prohibited["status"] == "rejected"
            )

            prohibited_function = await call(
                "execute_analytics_query",
                {
                    "sql": (
                        "SELECT pg_sleep(1) "
                        "FROM ai_mart.v_daily_sales"
                    )
                }
            )

            record(
                "Prohibited SQL function rejected",
                prohibited_function["status"] == "rejected"
            )

            for model in [
                "forecasting",
                "anomaly_detection",
                "delivery_risk"
            ]:

                response = await call(
                    "get_model_information",
                    {"model_name": model}
                )

                record(
                    f"ML report retrieval: {model}",
                    response["status"] == "success"
                    and bool(response["metadata"])
                )

            invalid_model = await call(
                "get_model_information",
                {"model_name": "../../.env"}
            )

            record(
                "Invalid model path rejected",
                invalid_model["status"] == "error"
            )

    metadata = {
        "executed_at": datetime.now(
            timezone.utc
        ).isoformat(),
        "transport": "stdio",
        "discovered_tools": tool_names,
        "tool_count": len(tool_names),
        "total_tests": len(results),
        "passed_tests": sum(
            result["passed"]
            for result in results
        ),
        "failed_tests": sum(
            not result["passed"]
            for result in results
        ),
        "execution_seconds": round(
            time.perf_counter() - start,
            3
        )
    }

    (REPORTS / "mcp_evaluation.json").write_text(
        json.dumps(results, indent=2),
        encoding="utf-8"
    )

    (REPORTS / "mcp_metadata.json").write_text(
        json.dumps(metadata, indent=2),
        encoding="utf-8"
    )

    print("\n=== MCP EVALUATION SUMMARY ===")
    print(json.dumps(metadata, indent=2))

    if metadata["failed_tests"]:
        raise SystemExit(
            "MCP VERIFICATION FAILED."
        )

    print("\nMCP PROTOCOL VERIFICATION PASSED.")


if __name__ == "__main__":

    asyncio.run(
        asyncio.wait_for(
            evaluate(),
            timeout=120
        )
    )
