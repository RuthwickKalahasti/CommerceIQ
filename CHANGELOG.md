# Changelog

CommerceIQ records observed implementation milestones and public release history. The original release tag is preserved.

## Unreleased — documentation corrections (2026-12-29)

- Clarify public release status, MIT licensing, dataset/report exclusions and recorded repository audit; no application changes.

## [1.0.0-rc.1] — 2026-12-28 UTC (published pre-release)

### Added

- Reproducible Python/SQL processing of the nine Olist source files: acquisition, profiling, Silver Parquet, quality gate and PostgreSQL load.
- Gold fact constellation with five dimensions, four facts and reconciled monetary totals.
- Twenty-four analytical views for executive, sales, customer, product, seller, logistics, payments, quality and advanced analytics.
- Seven Streamlit/Plotly dashboard pages, including predictive analytics and an AI business assistant.
- Three historical ML workflows: sales forecast, weekly anomaly detection and delivery-risk classification, with reports and persisted local artifacts.
- Curated knowledge base, TF-IDF cosine retrieval, schema discovery, constrained SQL generation, Gemini REST integration, actual MCP STDIO tools and LangGraph routing.
- Read-only AI role and 19 approved aggregate views, SQL AST restrictions, audit logs, evaluation reports and monitoring snapshot.
- Windows dependency pins, development dependency separation, Windows environment snapshot and Docker application deployment configuration.
- Bootstrap script with existing-installation Check and guarded Fresh paths.
- Git publication hygiene, environment templates and the five release documents.

### Changed and fixed

- Switched from stale global pip to the Python 3.13.2 project virtual environment.
- Isolated CommerceIQ PostgreSQL on host port 5433 without replacing the existing personal database.
- Corrected dashboard navigation, visual layout, chart labeling and Streamlit width compatibility.
- Replaced forecast console datetime rounding with numeric formatting.
- Corrected SQL guardrail Boolean-clause validation and reran the tests.
- Selected a provider model based on real generation connectivity, constrained structured outputs, added bounded HTTP retry and Decimal-safe verification.
- Verified Windows pywin32 imports after MCP initialization failure.
- Corrected regression table expectations to silver.payments and silver.reviews; kept original failure evidence and reran all 18 warehouse table counts.
- Resolved local Streamlit port conflict by identifying the prior CommerceIQ process.
- Forwarded Docker database host/port configuration into the MCP stdio child process; rebuilt and confirmed four Linux MCP tools.
- Recorded local deployment acceptance after a missing verification artifact was detected.

### Verification

- 38 data checks: 30 passes, eight warnings, zero blocking failures.
- Seven core and ten advanced analytical integrity checks passed.
- RAG top-5 hit rate 13/13 (small developer-authored retrieval test).
- SQL suite 33/33 after initial correction plus four Boolean checks; final security regression passed.
- MCP protocol 15/15; simulated-provider orchestration 20/20; live LLM evaluation 12/12.
- Final regression 12/12 consolidated: 11 initial passes retained plus one targeted correction, not a single fresh full rerun.
- Local Windows and Linux Docker seven-page visual acceptance; healthy Docker app; four Linux MCP tools passed.
- Offline visualization fixtures were exercised. Live Gemini generation was verified on Windows, not independently repeated inside Docker.
- Existing bootstrap Check passed without credential changes or warehouse rebuild.

### Known limitations

- Historical 2016–2018 dataset only; no current business feed or verified profit metric.
- Financial and operational data quality exceptions remain documented.
- Holt damped forecasting underperformed naive test baseline; anomaly detection has no ground-truth labels; delivery risk has low precision and uncalibrated outputs. Experimental only.
- TF-IDF is lexical, the corpus/evaluation set is small, and semantic correctness and security are not established for arbitrary inputs.
- The assistant depends on external Gemini availability for live questions; latency and transient server errors occur.
- Local single-user demo, no verified production authentication, remote hosting, secret manager, continuous monitoring, or deployment SLA.
- Fresh bootstrap has been prepared but not verified independently on a clean machine.
- Local deployment is not a public/cloud deployment. The source code was published as [v1.0.0-rc.1](https://github.com/RuthwickKalahasti/CommerceIQ/releases/tag/v1.0.0-rc.1).

## Unreleased / publication checklist

- [x] Local existing-installation and local Docker acceptance recorded.
- [x] Create release documentation package from verified console evidence and inspected configuration.
- [x] Extract/review the documentation in the actual project repository.
- [x] Developer recorded a final candidate scan (147 files, zero findings) and staging review before final exclusions.
- [x] MIT for original code; third-party data terms remain separate.
- [ ] Add reviewed, redacted dashboard screenshots if desired.
- [ ] Independently validate a clean installation and full regression.
- [x] Maintainer published initial commit and pre-release; read-only audit confirmed public contents.
- [ ] Consider separate production hardening only if publicly hosting the application.
