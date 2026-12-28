from pathlib import Path
from datetime import datetime, timezone
from collections import Counter, defaultdict
from statistics import mean, median
import csv
import json
import math

ROOT = Path(__file__).resolve().parents[2]
REPORT = ROOT / "reports" / "ai"
LOGS = ROOT / "logs"

REPORT.mkdir(parents=True, exist_ok=True)


def load_json(filename, default=None):

    path = REPORT / filename

    if not path.exists():
        return default

    return json.loads(
        path.read_text(encoding="utf-8-sig")
    )


def load_audit(path, prefixed=False):

    records = []
    malformed = 0

    if not path.exists():
        return records, malformed

    for line in path.read_text(
        encoding="utf-8-sig"
    ).splitlines():

        if not line.strip():
            continue

        try:

            if prefixed:
                line = line[line.index("{"):]

            record = json.loads(line)

            if not isinstance(record, dict):
                raise ValueError("Invalid audit record")

            records.append(record)

        except (ValueError, TypeError):
            malformed += 1

    return records, malformed


def percentile(values, p):

    if not values:
        return None

    values = sorted(values)

    position = (len(values) - 1) * p / 100

    lower = math.floor(position)
    upper = math.ceil(position)

    if lower == upper:
        return round(values[lower], 3)

    weight = position - lower

    return round(
        values[lower] * (1 - weight)
        + values[upper] * weight,
        3
    )


def summarize_latency(records):

    values = [
        float(r["execution_seconds"])
        for r in records
        if r.get("execution_seconds") is not None
    ]

    if not values:
        return {}

    return {
        "observations": len(values),
        "minimum_seconds": round(min(values), 3),
        "maximum_seconds": round(max(values), 3),
        "mean_seconds": round(mean(values), 3),
        "median_seconds": round(median(values), 3),
        "p95_seconds": percentile(values, 95)
    }


def summarize_requests(records):

    return {
        "request_count": len(records),
        "status_counts": dict(
            Counter(
                r.get("status", "unknown")
                for r in records
            )
        ),
        "intent_counts": dict(
            Counter(
                r.get("intent", "unknown")
                for r in records
            )
        ),
        "reported_input_tokens": sum(
            int(r.get("input_tokens") or 0)
            for r in records
        ),
        "reported_output_tokens": sum(
            int(r.get("output_tokens") or 0)
            for r in records
        ),
        "reported_total_tokens": sum(
            int(r.get("total_tokens") or 0)
            for r in records
        ),
        "sql_planning_attempts": sum(
            int(r.get("attempts") or 0)
            for r in records
        ),
        "requests_with_multiple_sql_plans": sum(
            int(r.get("attempts") or 0) > 1
            for r in records
        ),
        "latency": summarize_latency(records)
    }


assistant_records, malformed_assistant = load_audit(
    LOGS / "ai_assistant_audit.jsonl"
)

sql_records, malformed_sql = load_audit(
    LOGS / "ai_query_audit.log",
    prefixed=True
)

orchestration = load_json(
    "orchestration_evaluation.json", []
)

live_evaluation = load_json(
    "live_llm_evaluation.json", []
)

simulated_ids = {
    item["request_id"]
    for item in orchestration
    if item.get("request_id")
}

live_ids = {
    item["request_id"]
    for item in live_evaluation
    if item.get("request_id")
}

groups = defaultdict(list)
request_rows = []

for record in assistant_records:

    request_id = record.get("request_id")

    if request_id in simulated_ids:

        origin = "simulated_orchestration"

    elif request_id in live_ids:

        origin = "live_evaluation"

    elif int(record.get("total_tokens") or 0) > 0:

        origin = "other_provider_reported"

    else:

        origin = "unclassified"

    groups[origin].append(record)

    request_rows.append({
        "request_id": request_id,
        "timestamp": record.get("timestamp"),
        "origin": origin,
        "intent": record.get("intent"),
        "status": record.get("status"),
        "planning_attempts": record.get("attempts", 0),
        "input_tokens": record.get("input_tokens", 0),
        "output_tokens": record.get("output_tokens", 0),
        "total_tokens": record.get("total_tokens", 0),
        "execution_seconds": record.get(
            "execution_seconds"
        )
    })


live_records = (
    groups["live_evaluation"]
    + groups["other_provider_reported"]
)

intent_groups = defaultdict(list)

for record in live_records:

    intent_groups[
        record.get("intent", "unknown")
    ].append(record)


evaluation_files = {
    "rag": "rag_metadata.json",
    "sql_guardrails": "sql_guardrail_metadata.json",
    "additional_security": "final_security_evaluation.json",
    "mcp": "mcp_evaluation.json",
    "langgraph": "langgraph_verification.json",
    "orchestration": "orchestration_evaluation_summary.json",
    "live_llm": "live_llm_evaluation_summary.json"
}

evaluation_reports = {}

for name, filename in evaluation_files.items():

    report = load_json(filename)

    evaluation_reports[name] = {
        "file": filename,
        "available": report is not None,
        "data": report
    }


sql_success = [
    r for r in sql_records
    if r.get("status") == "success"
]

monitoring = {
    "generated_at": datetime.now(
        timezone.utc
    ).isoformat(),

    "assistant_requests_all": summarize_requests(
        assistant_records
    ),

    "request_origin_breakdown": {
        origin: summarize_requests(records)
        for origin, records in sorted(groups.items())
    },

    "identified_live_and_provider_reported_requests":
        summarize_requests(live_records),

    "live_performance_by_intent": {
        intent: summarize_requests(records)
        for intent, records in sorted(
            intent_groups.items()
        )
    },

    "sql_execution": {
        "total_audit_records": len(sql_records),
        "status_counts": dict(
            Counter(
                r.get("status", "unknown")
                for r in sql_records
            )
        ),
        "successful_queries": len(sql_success),
        "successful_query_latency":
            summarize_latency(sql_success),
        "total_rows_returned": sum(
            int(r.get("row_count") or 0)
            for r in sql_success
        ),
        "approved_view_usage": dict(
            Counter(
                r.get("view", "unknown")
                for r in sql_success
            )
        )
    },

    "audit_quality": {
        "malformed_assistant_records":
            malformed_assistant,
        "malformed_sql_records":
            malformed_sql,
        "matched_simulated_requests": len(
            groups["simulated_orchestration"]
        ),
        "matched_live_evaluation_requests": len(
            groups["live_evaluation"]
        ),
        "unclassified_requests": len(
            groups["unclassified"]
        )
    },

    "evaluation_reports": evaluation_reports,

    "limitations": [
        "SQL audit records include integration tests.",
        "SQL records cannot be reliably joined to every assistant request.",
        "Provider-reported tokens are not verified billing totals.",
        "Unclassified requests are excluded from live performance metrics.",
        "SQL planning attempts are not HTTP retry counts.",
        "HTTP retry counts are not yet captured in structured audit logs.",
        "Status error includes intentional rejection and operational failure.",
        "Small-sample percentiles are descriptive only.",
        "Historical logs are not production telemetry."
    ]
}

(REPORT / "ai_monitoring_summary.json").write_text(
    json.dumps(
        monitoring,
        indent=2,
        default=str
    ),
    encoding="utf-8"
)

fields = [
    "request_id",
    "timestamp",
    "origin",
    "intent",
    "status",
    "planning_attempts",
    "input_tokens",
    "output_tokens",
    "total_tokens",
    "execution_seconds"
]

with (
    REPORT / "ai_request_metrics.csv"
).open(
    "w",
    newline="",
    encoding="utf-8"
) as file:

    writer = csv.DictWriter(
        file,
        fieldnames=fields
    )

    writer.writeheader()
    writer.writerows(request_rows)


intent_rows = []

for intent, records in sorted(
    intent_groups.items()
):

    summary = summarize_requests(records)

    intent_rows.append({
        "intent": intent,
        "requests": summary["request_count"],
        "successful": summary["status_counts"].get(
            "success", 0
        ),
        "unsupported": summary["status_counts"].get(
            "unsupported", 0
        ),
        "errors": summary["status_counts"].get(
            "error", 0
        ),
        "total_tokens": summary[
            "reported_total_tokens"
        ],
        "average_latency_seconds": summary[
            "latency"
        ].get("mean_seconds"),
        "p95_latency_seconds": summary[
            "latency"
        ].get("p95_seconds")
    })

with (
    REPORT / "ai_intent_metrics.csv"
).open(
    "w",
    newline="",
    encoding="utf-8"
) as file:

    fields = [
        "intent",
        "requests",
        "successful",
        "unsupported",
        "errors",
        "total_tokens",
        "average_latency_seconds",
        "p95_latency_seconds"
    ]

    writer = csv.DictWriter(
        file,
        fieldnames=fields
    )

    writer.writeheader()
    writer.writerows(intent_rows)


print("\n=== COMMERCEIQ AI MONITORING ===")

print("\n--- REQUEST ORIGINS ---")

for origin, records in sorted(groups.items()):

    print(f"{origin}: {len(records)}")

print("\n--- IDENTIFIED LIVE PERFORMANCE ---")

print(json.dumps(
    monitoring[
        "identified_live_and_provider_reported_requests"
    ],
    indent=2
))

print("\n--- PERFORMANCE BY INTENT ---")

for row in intent_rows:
    print(json.dumps(row))

print("\n--- SQL EXECUTION ---")

print(json.dumps(
    monitoring["sql_execution"],
    indent=2
))

print("\n--- AUDIT QUALITY ---")

print(json.dumps(
    monitoring["audit_quality"],
    indent=2
))

print("\n--- EVALUATION REPORTS ---")

for name, report in evaluation_reports.items():

    status = (
        "AVAILABLE"
        if report["available"]
        else "MISSING"
    )

    print(f"[{status}] {name}")

print("\n--- GENERATED REPORTS ---")

for name in [
    "ai_monitoring_summary.json",
    "ai_request_metrics.csv",
    "ai_intent_metrics.csv"
]:

    path = REPORT / name

    print(f"{name}: {path.stat().st_size} bytes")

print("\nAI MONITORING REPORT GENERATED.")
