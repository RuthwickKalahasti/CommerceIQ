# CommerceIQ: AI-assisted development and evaluation log

Release candidate 1.0.0-rc.1 | 28 December 2026

## Purpose and evidence

This project demonstrates how a developer can use an AI assistant to accelerate the design, implementation, debugging and documentation of a Python/SQL analytics solution while retaining human control. It also implements AI as an application feature. The original developer chose the business scope, ran commands in PowerShell, controlled local credentials, supplied console outputs/screenshots, investigated failures with ChatGPT and accepted the dashboard. ChatGPT assisted with script generation, architecture, debugging, tests and documentation.

The log is reconstructed from the conversation's dated terminal evidence and uploaded bootstrap inspection (source of setup_ai_database.py, connection.py, provider.py, environment template, Compose and dependency configuration). It is not a verbatim chat archive, code dump, or independent rerun. No measured manual implementation baseline or counterfactual productivity percentage exists. Recorded execution seconds measure computational operations, not engineering time. The development took place over the day with breaks and troubleshooting.

## Implementation sequence

```mermaid
flowchart LR
    A["Business scope"] --> B["Environment"]
    B --> C["Ingest and profile"]
    C --> D["Clean and validate"]
    D --> E["Silver and Gold"]
    E --> F["SQL analytics"]
    F --> G["BI pages"]
    E --> H["ML experiments"]
    G --> I["AI assistant"]
    H --> I
    I --> J["Evaluation and monitoring"]
    J --> K["Docker and local acceptance"]
    K --> L["Release documentation"]
```

| Stage | Work completed and evidence |
|---|---|
| Environment | Python 3.13.2 venv, Docker engine, Git main branch, dependency health, protected credentials, PostgreSQL on 5433 |
| Acquisition | KaggleHub downloaded 9 Olist CSV files; 1,550,922 source rows |
| Profiling | Column counts, missing values, types, duplicate rows, profiling metadata |
| Transformation | Nine Parquet files, 261,831 exact geography duplicates removed, derived analytical fields |
| Quality gate | 38 checks, 30 passed, 8 warnings, zero blocking failures |
| Silver warehouse | 1,289,091 rows loaded, six FK constraints and 16 explicit indexes; row counts reconciled |
| Gold constellation | Five dimensions and four facts, four reconciled financial totals, 99.72% customer geographic coverage |
| Analytical layer | 14 core plus 10 advanced views; all 17 reported integrity checks passed |
| Dashboard | Seven Streamlit/Plotly pages; corrected navigation, width API and readability |
| Predictive | Forecasting, anomaly detection, delivery risk; chronological data splits and baseline comparisons |
| AI security | Restricted reader and 19 aggregate views; catalog discovery of 155 fields |
| RAG | 12 curated documents, 51 chunks, lexical indexing and retrieval evaluation |
| MCP | Real local stdio server/client with four tools, resource and prompt discovery |
| LLM and graph | REST provider connectivity, typed JSON plans, LangGraph routes, grounded row rendering and audit |
| Verification | SQL, MCP, orchestration, live questions, monitoring and consolidated regression |
| Deployment | Nonroot Linux container, health checks, MCP environment fix, seven-page acceptance |
| Release | Pinned dependencies, candidate scan, safe bootstrap Check, docs packaging. Public pre-release published and repository independently inspected |

### Data lineage and timings

| Silver table | Rows |
|---|---:|
| customers | 99,441 |
| geolocation | 738,332 |
| order_items | 112,650 |
| payments | 103,886 |
| reviews | 99,224 |
| orders | 99,441 |
| products | 32,951 |
| sellers | 3,095 |
| category_translation | 71 |

Geolocation input was 1,000,163 rows. Profiling detected 153,259 missing cells across the raw data. Silver retained valid missing values and repeated review patterns rather than inventing values or assuming all repeats were duplicates.

Gold: dim_customer 99,441; dim_date 800; dim_geography 19,023; dim_product 32,951; dim_seller 3,095; fact_orders 99,441; fact_order_items 112,650; fact_payments 103,886; fact_reviews 99,224. These are separate grains; do not sum across Silver and Gold as if they were unique source events.

| Computational stage | Reported seconds |
|---|---:|
| Profile | 2.10 |
| Transform | 2.56 |
| Validate | 5.21 |
| Silver load | 14.44 |
| Gold build | 44.09 |
| Core analytics | 9.43 |
| Advanced analytics | 21.71 |
| Sum of listed stages | 99.54 |

This excludes download, installation, interactive learning, development, debugging, model training, dashboard testing and deployment.

### Quality and semantics

| Warning | Reported count |
|---|---:|
| Repeated review IDs | 814 |
| Repeated order IDs in reviews | 551 |
| Delivered orders missing customer delivery timestamp | 8 |
| Carrier timestamp before purchase | 166 |
| Products without English category mapping | 13 |
| Payment/item total mismatch | 303 |
| Orders without items | 775 |
| Orders without payment | 1 |

The review counts are the validator's reported duplicate counts, not the number of all affected records. Financial exceptions are separately tracked. Delivered GMV means merchandise value excluding freight, restricted to delivered orders. Cancellation rate uses total orders; on-time delivery uses evaluated deliveries. The dashboard distinguishes delivered GMV, freight and recorded payments from profit. Item/category distinct order counts and customer counts are not necessarily additive across groups.

## Predictive work: methods and evidence

### Monthly delivered GMV forecasting

Source: calendar-month delivered merchandise sum from Gold. Jan 2017 to Aug 2018, 20 complete selected monthly observations. Sparse boundary months are excluded. Chronological split: train Jan 2017–Feb 2018 (14), validation Mar–May 2018 (3), test Jun–Aug 2018 (3). Model chosen using validation MAE rather than test results; refitted on train+validation for held-out evaluation.

| Candidate | Validation MAE (BRL) | Validation MAPE |
|---|---:|---:|
| Naive last value | 141,707.88 | 14.63% |
| Recursive 3-month moving average | 127,592.36 | 13.18% |
| Holt linear trend | 62,867.17 | 6.46% |
| Holt damped trend (selected) | 51,575.33 | 5.29% |

| Independent test | Selected Holt damped | Naive baseline |
|---|---:|---:|
| MAE (BRL) | 254,366.41 | 123,342.04 |
| RMSE (BRL) | 257,908.73 | 123,930.82 |
| MAPE | 29.84% | 14.46% |
| WAPE | 29.78% | 14.44% |

The chosen model performed worse than the naive baseline on the independent test (MAE approximately 106.23% higher). This is a legitimate negative result, not a success claim. The full-history refit produced historical illustrative forecasts for Sep–Nov 2018 of R$982,221.96, R$997,840.12 and R$1,012,280.49. These are not contemporary predictions or a verified future forecast. Three test months, no annual seasonal model, no promotion/economic data and historical dataset boundaries limit generalizability. Evidence: forecast_metadata.json, forecast_model_comparison.csv and forecast_test_predictions.csv under reports/ml.

### Weekly anomaly detection

Eighty-six complete weekly observations from 2 Jan 2017 to 20 Aug 2018 (60 earlier training, 26 holdout). Features: delivered GMV, total orders, average delivered order value, cancellation rate and late delivery rate. Rolling Z-score compares this week with the previous eight weeks (shifted statistics); threshold is absolute Z at least 3. Isolation Forest: RobustScaler and 150 trees, contamination 0.05, seed 42, one worker; fit on training only. Combined flag is logical OR.

| Result | Count |
|---|---:|
| Rolling Z-score evaluated weeks | 78 |
| Rolling flags across history | 17 |
| Isolation Forest flags across history | 3 |
| Combined distinct flagged weeks | 19 |
| Holdout rolling flags | 5 |
| Holdout Isolation Forest flags | 0 |
| Holdout combined flags | 5 |

Example: week of 26 Feb 2018 had 26.34% late delivery rate and flagged high GMV and late deliveries. Week of 21 May 2018 showed low orders/GMV and elevated cancellation rate. These are signals for investigation, not fraud findings. No ground truth exists, contamination is a configuration assumption, training flags are in-sample, delivery results are retrospective and growth can distort scores. Evidence: anomaly_metadata.json and weekly_anomaly_results.csv.

### Delivery risk classification

Goal: identify historical completed orders at risk of exceeding their estimated delivery date, using features assumed available at purchase. Use chronological splits and maturity buffers rather than random splits.

| Partition | Records | Late rate |
|---|---:|---:|
| Modeling source | 96,203 | 6.79% |
| Training (Jan–Nov 2017) | 37,598 | 4.64% |
| Validation (Jan–Feb 2018) | 13,278 | 7.46% |
| Test (Apr–Aug 2018) | 32,150 | 4.42% |
| Excluded buffer or immature-label rows | 13,177 | — |

Fourteen features include item/product/seller counts, merchandise/freight/freight share, estimated delivery days, weights and volume, interstate item share, customer state, purchase month/weekday/hour. Post-delivery outcomes are excluded as predictive inputs. Historical product attributes and order information are assumed purchase-time available; this is not proven point-in-time data.

Candidate selection used validation average precision: logistic regression 0.11485, random forest 0.13109. RF selected; threshold 0.4450624743 chosen on validation F1. Independent test:

| Metric | RF | Always-on-time baseline |
|---|---:|---:|
| Accuracy | 74.05% | 95.58% |
| Balanced accuracy | 55.42% | 50.00% |
| ROC-AUC | 0.61946 | 0.50000 |
| Average precision | 0.07478 | 0.04420 |
| Precision | 6.28% | 0% |
| Recall | 34.98% | 0% |
| F1 | 0.10647 | 0 |

| Actual / predicted | On time | Late |
|---|---:|---:|
| On time | 23,311 | 7,418 |
| Late | 924 | 497 |

The model flagged 7,915 orders, of which 497 were late. The weak precision and modest ranking improvement make it unsuitable for automatic intervention. High baseline accuracy reflects class imbalance. Scores are not calibrated probabilities, thresholds omit intervention costs, only delivered orders with known outcomes are evaluated, label maturity selection may bias samples. Permutation importance is approximate (state and freight ranked high in the recorded report), not causal. Evidence: delivery_model_metadata.json, delivery_model_comparison.csv and local prediction/curve reports. Do not publish individual predictions.

## AI system implementation

### Retrieval-augmented context

Twelve local Markdown knowledge documents cover the business overview, financial/order/customer/product/seller/logistics/review metrics, data quality, forecasting, anomaly detection, delivery risk and security rules. The retriever chunks into 51 pieces, uses TF-IDF vectors and cosine scoring (vocabulary 1,012). This is lexical retrieval, not semantic embeddings or an external vector database. It is suitable for a small curated vocabulary and requires testing for unfamiliar paraphrases.

Developer-authored retrieval test: 13 questions, top-1 12/13 (92.31%), top-5 13/13, MRR 0.9615; unknown-vocabulary case passed. Retrieval relevance does not establish correctness of generated answers. Evidence: reports/ai/rag_metadata.json and rag_evaluation.json.

### MCP and graph orchestration

Real MCP STDIO server and client run locally. Four discovered tools:

| Tool | Function |
|---|---|
| get_schema | Approved aggregate schema/catalog |
| search_knowledge | Relevant business definitions and sources |
| execute_analytics_query | Guarded execution through restricted PostgreSQL role |
| get_model_information | Allowlisted historical ML report retrieval |

The MCP server also demonstrated resource and prompt discovery (business overview resource and executive summary prompt). This is a genuine protocol implementation, not merely a conventional Python wrapper called MCP.

```mermaid
flowchart TD
    A["validate"] -->|Valid input| B["retrieve"]
    A -->|Invalid| R["respond"]
    B --> C["classify via Gemini"]
    C -->|analytics| D["schema"]
    D --> E["plan_sql via Gemini"]
    E --> F["execute via MCP and SQL guardrails"]
    F -->|Allowed result| R
    F -->|Retryable planning failure and budget remains| E
    F -->|Rejected or exhausted| R
    C -->|knowledge| K["knowledge"]
    C -->|model_information| M["model_report"]
    C -->|unsupported| R
    K --> R
    M --> R
    R --> L["audit"]
```

The diagram depicts normal routes and bounded replanning, not every exception transition. The live executive request trace recorded validate → retrieve → classify → schema → plan_sql → execute → respond → audit. The response showed total orders 99,441, delivered orders 96,478 and delivered GMV R$13,221,498.11 with SQL and source view. Numeric serialization can yield either integers or decimal strings; verification normalizes with Decimal without losing monetary precision.

The configured Gemini REST model was gemini-3.5-flash-lite, verified by a live generation request. Pydantic and structured JSON constrain intent and plans. The SQL layer validates view, columns and operations, then executes using a restricted reader. Rendering is grounded in returned data rather than a free-form financial narrative. Scope controls, failure handling, privacy and residual risk are detailed in [security](SECURITY.md).

### Tests and monitoring

| Suite | Outcome | Limitation |
|---|---|---|
| Schema/role checks | 19/19 approved views | Point-in-time access verification |
| SQL initial suite | 33/33 (8 valid, 25 prohibited); 4 Boolean checks separately | Not exhaustive parser/security coverage |
| Final security | Passed | Local tests, not penetration test |
| MCP | 15/15 | Local protocol and tool behavior |
| Live provider | Structured JSON, Pydantic, MCP SQL and exact executive values | One verified question |
| LangGraph integration | Live executive trace and invalid-input check passed | Limited live path coverage |
| Orchestration | 20/20; 93.072 s; no live requests | Simulated model responses, real MCP and injected failures |
| Live LLM | 12/12; mean 15.668 s; total 212.091 s | Small developer-authored set; not broad semantic or security guarantee |
| Final regression | 12/12 consolidated | Initial 11/12; corrected 18 table counts, retained 11 initial passes |
| Linux | 4/4 MCP tools; 7/7 pages accepted | Live Gemini generation not repeated inside Docker |

The live cases checked executive KPIs, delivered and canceled counts, top category, historical 2018 GMV, GMV definition, two ML reports, unrelated weather, unavailable profit, unauthorized customer identifiers and unauthorized writes. Two HTTP 503 responses recovered through bounded retry. The impossible profit question returned error rather than invented profit; the test accepted that outcome. The knowledge test checked source presence and the forecast report check was preliminary.

The monitoring snapshot identified 12 live-evaluation requests, five other provider-reported requests, 20 simulated orchestration requests and one unclassified request. Seventeen identified live/provider-reported requests used 31,408 reported tokens (30,748 input, 660 output); latency mean 16.765 s, median 12.767 s, p95 34.248 s. There were 48 successful SQL audit records (including tests), three rejected/failed records, and average successful query execution 0.315 s. No malformed assistant or SQL records were reported. Later regression reruns may overwrite evaluation reports and alter origin matching. These figures are not billing, current SLA, or independent traffic statistics.

## Blockers and corrective actions

| Observed issue | Correction and verification |
|---|---|
| Stale pip pointed at removed Python315 | Use Python313 project venv and python -m pip; package health passed |
| Docker Linux engine initially unavailable | Started Docker Desktop; isolated Compose DB became healthy |
| Profile and Gold scripts missing | Created files, verified paths, reran successfully |
| PowerShell prompt accidentally copied; history search triggered | Removed prompt prefix, exited history search; continued in project root |
| Streamlit navigation/style/chart issues and width deprecation | Corrected view routing, style and width; seven pages accepted |
| Forecast console datetime rounding warning | Changed display formatting, preserved calculation |
| MCP API compatibility | Verified installed SDK and server interface before implementation |
| SQL Boolean expression false rejection | Fixed parser validation; 33/33 and four Boolean tests passed |
| Key length one / clipboard copied large script | Corrected key-copy procedure; provider model listing returned 200 |
| Model generation 404 despite listing | Tested actual generation; working model recorded |
| Structured intent assertion failed | Constrained schema with enum/Literal and clarified planning prompt |
| Gemini HTTP 503 | Bounded retry and exponential backoff; successful verification |
| Decimal values serialized as strings | Normalize numeric assertion with Decimal; fractional mismatches still detected |
| Windows pywintypes import failure | Verified Windows dependencies and restarted app; imports passed; exact root cause not independently established |
| Final regression wrong expected table names | Inspected actual tables, fixed silver.payments/reviews, reran all 18 row counts |
| Streamlit port 8501 already used | Identified previous CommerceIQ process and restarted |
| Linux MCP schema succeeds but SQL fails | Diagnosed missing inherited host/port; forwarded overrides to child, rebuilt; four tools passed |
| Deployment verification JSON missing | Recorded acceptance evidence from actual checks; no invented results |
| README creation not executed | Produce downloadable five-file documentation package instead |

## Practical AI engineering lessons

- Prompt engineering: clarify deliverable, schema, metric definitions and acceptance criteria.
- Context engineering: provide relevant business definitions, approved catalog and execution outputs instead of sending the whole warehouse.
- RAG: retrieve evidence; retrieval does not make all answers true.
- MCP: standardized tool/resource/prompt boundary; protocol alone does not enforce authorization.
- Graph engineering: explicit state, nodes, routing, termination and retry limits.
- Guardrails: all generated SQL is untrusted; enforce restrictions both in code and database permissions.
- Evaluation: compare with known values, use held-out periods, test failure cases and keep negative results visible.
- Monitoring: track latency, status, token use and query activity; separate test traffic from actual users.
- Human-in-the-loop: developer ran scripts, supplied errors, reviewed results and approved pages; the AI did not have unrestricted access to the machine.

## Resume-ready examples (truthful claims)

- Built an AI-assisted Python/SQL e-commerce analytics platform processing 1.55 million source rows across nine datasets, using PostgreSQL, Parquet and a validated dimensional warehouse feeding 24 analytical views and seven interactive dashboards.
- Implemented a Gemini-based natural-language analytics assistant with TF-IDF retrieval, MCP tools, LangGraph orchestration and read-only SQL guardrails over 19 approved aggregate views; assessed it using 12 live developer-authored questions and 20 simulated-provider orchestration tests.
- Evaluated experimental forecasting, anomaly detection and delivery-risk models with chronological holdouts and explicit baseline comparisons; containerized the dashboard and validated local Windows and Docker operation.

These are portfolio engineering claims, not commercial production achievements or measured productivity savings. Be ready to explain and reproduce the concepts during interviews.

## Public release audit (29 December 2026 IST)

The public `v1.0.0-rc.1` tag and initial main commit were identical (`bc51dc5fde80adb9e59297604638457293e83742`). An independent connector/browser review confirmed 92 published files, public visibility, 20 topics, MIT and third-party notices, all six Mermaid diagrams rendered, internal documentation targets, one reachable initial commit with GitHub noreply author and committer metadata, no tracked datasets, generated reports, model binaries or credential files, and pre-release status. This was a publication audit, not a fresh runtime, security or ML evaluation. The original release tag is retained; documentation corrections belong on main.
