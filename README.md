# CommerceIQ

**AI-powered e-commerce and logistics intelligence platform** | Release candidate 1.0.0-rc.1

An end-to-end analytics portfolio project by K Ruthwick Sai. CommerceIQ converts historical Brazilian marketplace transactions into a validated dimensional warehouse, interactive business intelligence, experimental predictive analytics and a constrained natural-language business assistant.

Built using Python and SQL, with ChatGPT-assisted development and human-controlled execution, validation and acceptance. The application uses Gemini at runtime for structured intent classification and SQL planning. These are separate uses of AI.

> Status: validated on an existing Windows installation and a local Linux Docker deployment on 28 December 2026. Seven dashboard pages visually accepted by the developer on both environments. This is a portfolio release candidate, not a production system, public deployment or independently audited product. A clean-machine installation has not yet been verified.

## Business problem

Marketplace teams need to understand sales performance, customer retention, product and seller concentration, delivery reliability and customer experience. CommerceIQ combines these perspectives in one analytical application and allows business users to ask selected questions in natural language without granting the language model unrestricted database access.

## Project at a glance

| Scope | Verified result |
|---|---:|
| Source CSV files | 9 |
| Source rows across files | 1,550,922 |
| Exact duplicate geolocation rows removed | 261,831 |
| Cleaned rows | 1,289,091 |
| Compressed Silver Parquet | 52.28 MB (reported) |
| Silver tables / Gold tables | 9 / 9 |
| Gold dimensions / facts | 5 / 4 |
| Analytical views | 24 |
| Approved aggregate AI views | 19 (155 columns) |
| Interactive dashboard pages | 7 |
| Experimental predictive workflows | 3 |
| Knowledge documents / retrieval chunks | 12 / 51 |
| MCP tools | 4 |

Counts refer to the historical dataset or recorded build, not live commerce activity.

## Architecture

```mermaid
flowchart TD
    A["Olist CSVs - Bronze/raw"] --> B["Python profiling and transformation"]
    B --> C["Silver Parquet"]
    C --> D{"Data quality gate"}
    D -->|Pass with documented warnings| E["PostgreSQL Silver - 9 tables"]
    D -->|Blocking failures| F["Stop and investigate"]
    E --> G["Gold dimensional constellation - 9 tables"]
    G --> H["Analytics - 24 SQL views"]
    H --> I["Streamlit and Plotly - 7 pages"]
    G --> J["Forecasting, anomaly detection, delivery risk"]
    J --> K["ML reports and local model artifacts"]
    K --> I
    H --> L["Approved AI mart - 19 views"]
    M["12 knowledge documents"] --> N["TF-IDF retrieval"]
    I --> O["LangGraph assistant"]
    O --> P["Gemini structured planning"]
    O --> Q["Local MCP server over stdio"]
    Q --> N
    Q --> R["SQL guardrails and read-only role"]
    R --> L
    Q --> K
    O --> S["Audit and monitoring"]
```

### Dimensional warehouse

The Gold layer is a fact constellation: several facts share applicable conformed dimensions. Each fact retains its own grain. The diagram is conceptual, not a declaration of physical foreign-key constraints for every displayed relationship.

```mermaid
flowchart LR
    C["dim_customer"] --> O["fact_orders - order"]
    C --> I["fact_order_items - order item"]
    D["dim_date"] --> O
    D --> I
    P["dim_product"] --> I
    S["dim_seller"] --> I
    G["dim_geography"] --> C
    G --> S
    O --> Y["fact_payments - payment record"]
    O --> R["fact_reviews - review record"]
    O --> V["Order-grain analytics"]
    I --> W["Item-grain analytics"]
    Y --> X["Payment analytics"]
    R --> Z["Review analytics"]
```

Orders, items, payments and reviews are not joined indiscriminately. One-to-many child facts are aggregated or kept at their natural grain before combining metrics, preventing fan-out of merchandise and payment values. Customer retention uses the persistent customer unique ID, not the order-specific customer ID. Geographic enrichment resolves ZIP/state matches; customer mapping coverage was 99.72%.

### Technology

| Layer | Implementation |
|---|---|
| Ingestion and ETL | Python 3.13.2, KaggleHub, pandas, NumPy, PyArrow, Parquet |
| Validation | Pandera, key checks, referential integrity, business rules, financial reconciliation |
| Storage and SQL | PostgreSQL 16, SQLAlchemy, psycopg, SQL, Docker Compose |
| Business intelligence | Streamlit, Plotly |
| Predictive analytics | Statsmodels, scikit-learn, Joblib |
| AI assistant | Gemini REST, Pydantic, TF-IDF cosine retrieval, MCP stdio, LangGraph, SQLGlot |
| Operations | Local audit logs, evaluation reports, Docker, Git, pinned requirements |

## Dataset and quality

Source: [Brazilian E-Commerce Public Dataset by Olist](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce), historical 2016–2018 observations. The nine original files cover orders, customers, sellers, products, items, payments, reviews, geography and category translations. Download through the ingestion script; raw data is not bundled in this documentation or intended for redistribution with the repository. Review the dataset's applicable terms before redistribution.

| Data quality gate | Result |
|---|---:|
| Checks | 38 |
| Passed | 30 |
| Warnings | 8 |
| Blocking failures | 0 |
| Silver foreign keys / explicit indexes | 6 / 16 |
| Core and advanced analytics integrity checks | 7 + 10 |

Warnings include repeated reviews, missing delivery timestamps, inconsistent carrier dates, unmapped product categories, payment mismatches and missing child records. They are retained as known limitations rather than silently invented or corrected.

### Financial reconciliation

| Measure (all recorded orders unless stated) | BRL |
|---|---:|
| Merchandise value | 13,591,643.70 |
| Freight | 2,251,909.54 |
| Item total (merchandise + freight) | 15,843,553.24 |
| Recorded payments | 16,008,872.12 |
| Delivered GMV (merchandise only) | 13,221,498.11 |
| Delivered recorded payments | 15,422,461.77 |

All four source-to-Gold monetary totals reconciled. At order level there were 98,362 matched and 1,079 exception records (775 missing items, 303 mismatches, one missing payment). These are not proof of fraud or loss. Delivered GMV excludes freight and is not net revenue or profit. Costs, refunds and margin cannot be inferred reliably from the available fields.

## Business findings

| Historical KPI | Result |
|---|---:|
| Total / delivered / canceled orders | 99,441 / 96,478 / 625 |
| Delivery / cancellation rate | 97.02% / 0.63% |
| On-time rate among evaluated delivered orders | 93.23% |
| Mean delivery duration | 12.56 days |
| Average delivered order value | R$137.04 |
| Average order review score | 4.09 / 5 |
| Unique customers / delivered customers | 96,096 / 93,358 |
| Delivered repeat customers | 2,801 (3.00%) |
| Recorded delivered GMV in calendar 2018 | R$7,218,125.12 |

- **Assortment:** 18 of 74 categories accounted for 81.29% of delivered GMV. Health and beauty was the leading category at R$1,233,131.72. Prioritize assortment and availability investigation in core categories.
- **Retention:** the top customer-value decile represented 41.10% of delivered GMV. The rule-based RFM segmentation identified 13,580 inactive high-value customers with R$3.78 million in historical merchandise value. That is not a forecast of recoverable sales; test retention campaigns using current consented data.
- **Fulfillment:** orders delivered on time or early averaged 4.29/5 in reviews; those 8–14 days late averaged 1.67/5. Delivery duration and review score had correlation approximately −0.334. Investigate seller/carrier regions and delivery promises; correlation is not causation.
- **Seller concentration:** the ten highest-GMV sellers contributed 13.27%; the top 100 contributed 45.52%. Assess supply exposure, not seller profitability.
- **Cohorts:** weighted month-one retention was 0.45% in the reported analysis. Historical observation boundaries and marketplace-specific behavior constrain interpretation.

## Dashboard

| Page | Decision support |
|---|---|
| Executive Overview | KPIs, historical trends, order status, geographic and business summaries |
| Sales and Revenue | Delivered GMV, sales trends, payments and category performance |
| Customer Intelligence | Customer value, repeat behavior, RFM and cohort retention |
| Product and Seller Analytics | Category contribution, Pareto/ABC and seller concentration |
| Logistics and Operations | Delivery reliability, freight, geography and review impact |
| Predictive Analytics | Historical forecasts, anomaly flags and risk-model evaluation |
| AI Business Assistant | Natural-language questions, approved SQL results, knowledge references, model reports, charts and execution traces |

All seven pages were visually accepted on Windows and Docker. The AI visualization renderer was additionally exercised offline with saved/synthetic fixtures. A separate screenshot gallery can be added after reviewing and redacting images; no screenshots are bundled in this release documentation.

## Predictive analytics: experimental results

| Workflow | Approach | Holdout evidence |
|---|---|---|
| Monthly GMV | Naive, 3-month moving average, Holt linear and damped trend | Holt damped selected on validation, but test MAE R$254,366 vs naive R$123,342; test MAPE 29.84% vs 14.46% |
| Weekly anomalies | Shifted 8-week Z-score and Isolation Forest | 5 of 26 holdout weeks flagged by rolling statistics; none by Isolation Forest |
| Delivery risk | Logistic regression versus random forest | RF test ROC-AUC 0.6195, average precision 0.0748, precision 6.28%, recall 34.98% |

These results deliberately expose limitations. The forecasts are historical demonstrations (not current market predictions); anomaly labels lack ground truth; risk scores have low precision and are not calibrated probabilities. None are approved for operational decisions. See [AI development log](AI_DEVELOPMENT_LOG.md) for splits, evaluations and limitations.

## AI business assistant

The runtime assistant uses a small, manually authored business knowledge base with TF-IDF cosine similarity (lexical retrieval, not dense embeddings). Gemini produces structured intent and SQL plans; LangGraph orchestrates bounded routes. The local MCP server exposes schema discovery, knowledge retrieval, guarded analytical SQL and allowlisted model-report retrieval. Responses are based on retrieved evidence and verified query output rather than unrestricted model-generated financial claims.

Example questions:

- What are total orders, delivered orders and delivered GMV across the historical dataset?
- Which product category has the highest delivered GMV?
- What does delivered GMV mean, and why is it different from profit?
- Show the delivery risk model evaluation and limitations.

The assistant is scoped to the historical dataset. It does not inherit dashboard filters automatically and does not implement persistent conversational memory. It refuses or fails safely on tested unavailable metrics, unrelated questions and unauthorized requests. The application is local, but the model API is external.

| Evaluation | Recorded result |
|---|---|
| RAG retrieval | Top-1 12/13; top-5 13/13; MRR 0.9615 |
| SQL initial regression after correction | 33/33, plus 4 Boolean checks |
| MCP protocol | 15/15 |
| Orchestration | 20/20 with simulated provider and real local MCP |
| Live LLM evaluation | 12/12 developer-authored cases |
| Final regression | 12/12 consolidated (11 initial passes + corrected warehouse retest) |
| Linux MCP runtime | 4/4 tools |

These are bounded developer-run checks, not universal accuracy or security guarantees. See [security](SECURITY.md) and [AI development log](AI_DEVELOPMENT_LOG.md).

## Getting started

Use Python 3.13.2, Windows PowerShell 5.1 or later, Git and Docker Desktop with the Linux engine running. The existing installation can be checked from the repository root:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/bootstrap.ps1 -Mode Check
```

For a genuinely empty installation, the prepared bootstrap is described in [deployment](DEPLOYMENT.md). Fresh execution has not yet been validated. Do not use Fresh against an existing warehouse.

Local Windows dashboard: http://127.0.0.1:8501

Local Docker dashboard: http://127.0.0.1:8504

A configured Gemini API key is required for live assistant questions; the rest of the dashboard uses local data and reports. Model availability and API charges depend on the provider account. See deployment for generated credentials and environment files.

## Repository map

```text
dashboard/                  Streamlit app, shared components, seven views
src/ingestion/              Dataset acquisition
src/transformation/         Silver Parquet cleaning
src/validation/             Profiling, quality gate and regression
src/database/               Database connection, Silver load and Gold build
src/analytics/              Core and advanced marts
src/ml/                     ML profiling, training and evaluation
src/ai/                     Retrieval, provider, SQL guards, MCP, graph and tests
sql/                        Gold and analytical SQL definitions
docs/knowledge_base/        Business definitions and safety rules
scripts/                    Bootstrap and repository scan
reports/                    Generated audit/evaluation evidence, excluded from Git
models/                     Locally generated artifacts, excluded from Git
data/                       Local raw and processed data, excluded from Git
compose.yaml                Database service
compose.app.yaml            Application service
Dockerfile                  Linux application image
requirements.txt            Pinned runtime dependencies
requirements-dev.txt        Development dependencies
requirements-lock-windows.txt  Windows environment snapshot
.env.example                Database configuration template
.env.ai.example             AI configuration template
```

## Documentation

- [Deployment and reproduction](DEPLOYMENT.md)
- [Security architecture and limitations](SECURITY.md)
- [AI-assisted implementation and evaluation log](AI_DEVELOPMENT_LOG.md)
- [Release history and known issues](CHANGELOG.md)

## Reproducibility and attribution

The reported results derive from developer-supplied terminal outputs and acceptance checks on 28 December 2026, cross-checked with the uploaded source/configuration inspection. They were not independently rerun while preparing this documentation. Run the scripts to regenerate local data, reports and model files. Measured pipeline execution timings do not measure the time saved by AI assistance; no manual-development control baseline was collected.

Source attribution: Olist dataset; respective open-source Python and database dependencies. The source repository and [v1.0.0-rc.1 pre-release](https://github.com/RuthwickKalahasti/CommerceIQ/releases/tag/v1.0.0-rc.1) are public. This is not a public application deployment. Do not assume permission to redistribute dataset files or model artifacts.

## License and third-party data

Original CommerceIQ software is available under the [MIT License](LICENSE).

The Olist dataset and applicable dataset-derived material are subject
to separate licensing terms. See [Third-Party Notices](THIRD_PARTY_NOTICES.md).

Generated reports are retained locally and can be reproduced using
the documented implementation workflows.
