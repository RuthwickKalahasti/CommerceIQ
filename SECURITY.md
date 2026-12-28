# CommerceIQ security and responsible AI

Release candidate 1.0.0-rc.1 | 28 December 2026

## Scope and trust model

CommerceIQ is a local, single-developer historical analytics portfolio application. Its defense-in-depth controls reduce the capabilities granted to the natural-language assistant. They are not a security certification, comprehensive penetration test or production authorization. The ordinary BI dashboard accesses the warehouse using its configured database owner connection; only the AI query path uses the restricted reader. The app container can read both environment files, so logical separation does not protect against arbitrary code execution in the application process.

Do not expose the dashboard or MCP server to untrusted networks. There is no verified multi-user authentication, authorization, tenant isolation or production rate limiting.

```mermaid
flowchart TD
    U["User question - untrusted input"] --> V["Input validation and scope routing"]
    V --> R["Retrieve approved knowledge"]
    R --> L["External Gemini - structured JSON"]
    L --> P["Pydantic plan validation"]
    P --> M["Local MCP stdio"]
    M --> S{"SQLGlot allowlist and query restrictions"}
    S -->|Rejected| E["Safe error / bounded replanning"]
    S -->|Allowed| DB["Restricted PostgreSQL reader"]
    DB --> A["19 approved aggregate views"]
    A --> O["Bounded results and deterministic formatting"]
    O --> U
    V --> X["Assistant audit"]
    S --> Y["SQL audit"]
```

The external model is not trusted to enforce database permissions. The execution layer and database independently restrict what it can do.

## Database access

The original source inspection shows that setup creates or configures the dedicated role `commerceiq_ai_reader` with LOGIN, NOSUPERUSER, NOCREATEDB, NOCREATEROLE, NOINHERIT, NOREPLICATION and NOBYPASSRLS. Its membership check rejects unexpected memberships. The role is granted CONNECT and USAGE on the dedicated `ai_mart` schema, with explicit view access. PUBLIC access to ai_mart is revoked. Verification confirmed read access to all 19 approved views, no direct warehouse access through the tested role, and denied AI-mart writes.

| Role configuration | Setting |
|---|---|
| Default transaction | Read-only |
| Statement timeout | 8 seconds |
| Lock timeout | 2 seconds |
| Idle-in-transaction timeout | 15 seconds |
| Search path | pg_catalog, ai_mart |
| Allowed data | Approved aggregate views only |

The read-only setting is not sufficient on its own; grants, query validation and tests matter. The setup script uses the database owner to configure the role. It refuses to regenerate missing local credentials if the role already exists, to avoid silently changing existing configuration.

Approved views:

| Group | Views in ai_mart |
|---|---|
| Executive and sales | v_executive_kpis, v_daily_sales, v_monthly_sales, v_daily_state |
| Product and geography | v_category_performance, v_category_pareto, v_state_performance, v_category_month_state, v_geographic_logistics |
| Delivery | v_monthly_logistics, v_delivery_review_impact, v_delivery_correlation |
| Customer | v_rfm_summary, v_cohort_retention, v_customer_value_distribution |
| Payments and quality | v_payment_performance, v_payment_installments, v_reconciliation, v_review_performance |

The catalog contains 155 columns. The setup verifies that forbidden identifier columns (order_id, customer_id, customer_unique_id, review_id) are not exposed through the approved view definitions. Aggregation is not differential privacy; small groups may disclose information. Do not extend the catalog with individual records or review texts.

## SQL execution guardrails

SQLGlot parses the generated SQL and the application checks it against a deliberately narrow supported analytical subset:

- One SELECT statement, one approved schema-qualified view, recognized columns and allowlisted functions.
- Bounded result size (maximum 200 rows), with explicit row-count and possible-truncation metadata.
- Reject unsupported clauses and expressions such as joins, subqueries, recursive CTEs, UNION, SELECT INTO, locking clauses and comments.
- Reject DDL, DML, multiple statements, unapproved schemas/views, system catalog queries and disallowed functions such as file-reading, sleep and configuration changes.
- Only approved, simple analytical patterns are supported; legitimate complex analytical questions can be refused.
- Query execution uses the restricted database role in addition to parser checks; generic errors avoid disclosing internal connection details.

Do not remove any guard for convenience. The allowlist is intentionally restrictive, and parser behavior can change with dependency upgrades. Test both allowed queries and adversarial queries after changes. Correct SQL syntax alone does not ensure correct metric semantics (e.g. summing percentages, overlapping distinct counts, or misinterpreting GMV as profit).

## Runtime AI controls

- Validate input before model calls. Empty, oversized and invalid-type inputs were tested.
- Route using structured intent, not arbitrary tool execution. Pydantic validates model output before use.
- Retrieve business definitions from a local curated corpus. The knowledge content is evidence, not authority to expand permissions.
- Allow only MCP tools defined by the local server. Model-report access uses allowlisted names rather than arbitrary paths.
- Limit SQL planning to two attempts and stop when evidence cannot be obtained.
- Gemini requests use HTTPS, a configured API key in a header, a 45-second request timeout, no redirects, structured JSON, temperature 0 and maximum 2,048 output tokens in the inspected provider code.
- Retry only HTTP 500/502/503/504 up to three total attempts with 5- and 10-second backoffs. Network exceptions fail safely; this is not an unlimited retry circuit.
- Final analytics answer formatting is based on the returned rows. It can still faithfully display the result of a semantically incorrect query. Use verified business definitions and review nontrivial outputs.
- Conversation display history is bounded, not durable conversational memory. Dashboard filter settings are not automatically passed to the assistant.

## Secrets and repository publication

Two private files exist locally: `.env` contains warehouse owner configuration; `.env.ai` contains the restricted role and Gemini key. Keep both inaccessible to untrusted users, outside Git, and never paste their content into logs, screenshots, issues or chat. The templates `.env.example` and `.env.ai.example` contain placeholders only.

The checked-in Docker configuration mounts credentials read-only at runtime rather than intentionally baking them into the image. The app can nevertheless read those files. Host bindings are local only, and the application runs as a non-root user with capability drops and no-new-privileges. No secret manager or isolated service identity has been deployed.

Review Git exclusions for these representative paths:

```text
.env
.env.ai
.streamlit/secrets.toml
data/raw/
data/processed/
models/*.joblib
logs/
reports/financial_exceptions.csv
reports/ml/delivery_test_predictions.csv
reports/ai/ai_request_metrics.csv
reports/ai/live_llm_evaluation.json
reports/release/bootstrap_inspection.txt
```

The inspected Git ignore also excludes multiple internal evaluation, backup and incident files. All generated reports are excluded from public Git history at the audited release; regenerate them locally. Review contents and dataset terms before any future redistribution. Do not assume ignore rules remove previously tracked files.

```powershell
git check-ignore .env .env.ai
git status --short
git ls-files --others --exclude-standard
```

The preliminary candidate scan reported 173 files scanned and three local secret variables checked, with no findings reported. A subsequent developer-run scan reported 147 candidates scanned, three secret variables checked, zero findings, zero large files and zero skipped files before further exclusions. The independent publication audit confirmed no tracked credential files, datasets, reports or model binaries in the 92-file release tree, and verified noreply commit metadata. This does not establish absence of all secrets; repeat the scan and manually review before future publication. Scanners can miss encoded credentials, accidental identifiers and contextual leaks. If an actual credential was exposed, revoke/rotate it with its provider and remove it from any committed history before publication.

## Data sent to external services

The ingestion script downloads data from Kaggle. During live assistant requests, Gemini receives the question plus relevant business context and, for SQL planning, the approved schema/catalog and necessary planning instructions. Do not enter personal or confidential information. The database and MCP server remain local, but live AI is not entirely offline. API costs, data handling and model availability depend on the provider account and configuration. There is no claim of a particular commercial data retention policy.

## Security and reliability evidence

| Verification | Result and scope |
|---|---|
| AI role verification | 19 approved views read; direct warehouse and AI writes denied in checks |
| SQL guardrail suite | 33/33 after Boolean fix; four additional Boolean checks passed |
| Final security regression | Passed in recorded final regression; additional security report available locally |
| MCP verification | 15/15 including discovery, execution, prohibited SQL and invalid model path |
| Orchestration | 20/20 simulated provider / real local MCP; tested bounded retries, failures and unavailable evidence |
| Live evaluation | 12/12 developer-authored questions including scope, unavailable profit, unauthorized identifier and write requests |
| Linux MCP | All four tools passed after subprocess environment correction |
| Regression | 12/12 consolidated, retaining 11 prior passes and rerunning one corrected table-count check |

These tests are limited examples, not exhaustive controls. Distinguish a refusal from a transport error and from an incorrect analytical answer. The live unavailable-profit case returned an error and was accepted as not inventing profit. It is not proof that every impossible metric will be rejected.

## Monitoring

Assistant audit records include request ID, intent, status, graph trace, SQL planning attempts, reported tokens and execution duration. SQL records include query ID, query hash, view, status, row count and timing. A monitoring snapshot separated simulated evaluation from identified live/provider-reported activity: 17 requests, 31,408 reported tokens, mean 16.765 s and p95 34.248 s; 13 successful, three unsupported, one error. Forty-eight SQL successes (including test traffic) averaged 0.315 s. This is a historical snapshot, not current telemetry.

The monitor is local and report-based, not continuous production observability. Retry events appear in console output and are not fully structured in the snapshot; origins can be imperfect after test reports are overwritten. Reported tokens are not billing totals. Review and retain logs privately, define retention, and avoid logging provider keys or raw sensitive inputs.

## Before any public or production deployment

- Independent clean deployment and security review, including adversarial query and prompt-injection tests.
- Identity/authentication, authorization per user, tenant separation if needed, TLS and network access controls.
- Separate service identities and processes for BI and AI, secret manager, rotation and least-privilege provisioning.
- Data classification, aggregate privacy review, retention, legal/dataset terms and approved provider handling.
- Rate limits, concurrency limits, abuse monitoring, budget limits, structured retries, alerts and incident response.
- Backup/restore drills, dependency vulnerability scanning, disaster recovery, model and semantic accuracy regression.
- Business acceptance of prediction thresholds, prospective validation and monitoring before model use.

Responsible disclosure: no public contact or repository issue address is established yet. Do not post secrets or actual exploit data publicly; use a private channel with the project maintainer once available.
