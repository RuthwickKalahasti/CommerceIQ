# CommerceIQ deployment and reproduction

Release candidate 1.0.0-rc.1 | 28 December 2026

## Supported evidence and prerequisites

The existing Windows installation was verified using Python 3.13.2, PowerShell 5.1, PostgreSQL 16 in Docker Desktop and the pinned Python environment. The local Linux amd64 application image was built and its four MCP tools and seven dashboard pages were checked. A clean-machine bootstrap and public/cloud deployment have not been verified.

Requirements: Python 3.13.2, Git, Docker Desktop (Linux containers), Docker Compose, network access for dependencies and the Olist dataset, and sufficient local disk/memory. Gemini access is optional for developing the data/BI portions but required to exercise the live assistant. The verified development laptop had approximately 16 GB RAM. Do not assume this is a tested minimum.

The project uses a separate PostgreSQL container and port 5433, avoiding the existing personal_ai_postgres service on 5432. Do not stop, delete or overwrite unrelated containers or volumes.

## 1. Check an existing project (recommended for the original installation)

Open PowerShell, not the Python interpreter. Paste commands without the PowerShell prompt prefix.

```powershell
Set-Location D:\Projects\CommerceIQ
docker compose up -d postgres
docker compose ps
powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/bootstrap.ps1 -Mode Check
```

The original developer successfully ran Check against the existing installation. It confirmed connection and dependencies without rebuilding the warehouse or changing credentials. If the Docker daemon is unavailable, open Docker Desktop and wait until the Linux engine is ready.

Direct checks:

```powershell
.\.venv\Scripts\python.exe --version
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m src.database.connection
```

Use the virtual environment's Python with `-m pip`, not bare pip (the workstation originally resolved a stale Python 3.15 launcher).

## 2. Fresh installation (prepared, not yet verified)

Use a new, empty working installation of the source. The script is designed to refuse Fresh when it detects existing environment credentials or CommerceIQ container/volume state. Do not bypass this protection. Back up the database and credentials before any rebuild. A clean installation requires access to the upstream dataset; the public repository intentionally excludes raw data, Parquet, local models and sensitive artifacts.

From the repository root, after reviewing the script:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/bootstrap.ps1 -Mode Fresh
```

The prepared workflow creates the Python environment, installs runtime requirements, creates local configuration, starts PostgreSQL, acquires and transforms data, validates it, loads the warehouse, builds analytics and ML reports, and prepares AI access and retrieval. The optional `-LaunchDocker` switch is intended to build and launch the local application container. The fresh path and this switch have not been accepted on a new machine.

Use the command above OR the manual sequence below; do not run both against an existing warehouse simply to verify installation.

### Manual reproduction order (fresh target only)

If diagnosing bootstrap or teaching the pipeline, reproduce these phases in order. The source inspection verified the referenced module paths. Some build scripts change or replace database objects, so treat them as initialization operations, not read-only health checks. Stop after a failing gate; inspect its report first.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip check
```

Create a private `.env` from the template **only if none exists**. Replace the password placeholder with a unique strong password locally before initializing PostgreSQL. Do not copy over an existing file.

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
notepad .env
```

Expected keys (no real values here):

```dotenv
POSTGRES_USER=commerceiq
POSTGRES_PASSWORD=replace_with_secure_password
POSTGRES_DB=commerceiq
POSTGRES_HOST=127.0.0.1
POSTGRES_PORT=5433
```

The initial PostgreSQL password is set at first volume initialization; changing `.env` later does not automatically rotate the existing database credential.

```powershell
docker compose up -d --wait postgres
.\.venv\Scripts\python.exe -m src.database.connection
.\.venv\Scripts\python.exe src/ingestion/download_data.py
.\.venv\Scripts\python.exe src/validation/profile_data.py
.\.venv\Scripts\python.exe src/transformation/transform_data.py
.\.venv\Scripts\python.exe src/validation/validate_data.py
```

Inspect validation first. The recorded gate accepted 30 passes, 8 warnings and no blocking failures. Do not proceed if the gate fails.

```powershell
.\.venv\Scripts\python.exe src/database/load_warehouse.py
.\.venv\Scripts\python.exe src/database/build_gold.py
.\.venv\Scripts\python.exe src/analytics/build_analytics.py
.\.venv\Scripts\python.exe src/analytics/build_advanced_analytics.py
.\.venv\Scripts\python.exe src/ml/profile_ml_data.py
.\.venv\Scripts\python.exe src/ml/sales_forecasting.py
.\.venv\Scripts\python.exe src/ml/anomaly_detection.py
.\.venv\Scripts\python.exe src/ml/delivery_risk.py
```

Check reports under `reports/` and `reports/ml/`. Regenerate missing artifacts from these scripts rather than fetching untrusted serialized models.

### AI setup

```powershell
.\.venv\Scripts\python.exe -m src.ai.setup_ai_database
.\.venv\Scripts\python.exe -m src.ai.discover_schema
.\.venv\Scripts\python.exe -m src.ai.build_knowledge_base
.\.venv\Scripts\python.exe -m src.ai.test_sql_guardrails
.\.venv\Scripts\python.exe -m src.ai.test_final_security
.\.venv\Scripts\python.exe -m src.ai.test_mcp
```

On a fresh database, the inspected setup module creates the restricted role and generates `.env.ai` itself, with a random role password. Do not initialize this file by copying the template before setup; a role with missing credentials triggers a protective error. If the role already exists, preserve both its existing database and local configuration. The final hardening module and security test are part of the source; if a fresh installation differs from the recorded permissions, stop and inspect before applying hardening using the administrator connection.

Once `.env.ai` is generated, edit it locally:

```powershell
notepad .env.ai
```

Keep the generated AI_DB_USER and AI_DB_PASSWORD unchanged. Set AI_PROVIDER to gemini, AI_MODEL to gemini-3.5-flash-lite (the working identifier in the recorded test), and GEMINI_API_KEY to your own valid key. The OPENAI_API_KEY slot is reserved configuration, not proof of a working alternative runtime provider. Model availability, quotas and cost may change. Never paste the key into chat, screenshots, command history or a commit.

Optional **live** API checks (may incur charges):

```powershell
.\.venv\Scripts\python.exe -m src.ai.verify_provider
.\.venv\Scripts\python.exe -m src.ai.test_assistant_graph
```

The provider verification uses real requests. It is not required for a completely offline test. Missing or invalid API configuration makes live assistant functionality unavailable.

## 3. Run native Windows dashboard

```powershell
.\.venv\Scripts\python.exe -m streamlit run dashboard/app.py
```

Open http://127.0.0.1:8501. Stop the running server with Ctrl+C in its terminal. If port 8501 is occupied, check which process owns it; do not terminate unrelated processes. Use an alternate port for a temporary local test if necessary.

If Windows MCP import reports missing pywintypes, verify `pywin32` is installed in the intended environment and restart Streamlit after any dependency change:

```powershell
.\.venv\Scripts\python.exe -c "import pywintypes, win32api, win32file; print('Windows imports OK')"
```

## 4. Build and run local Docker deployment

The database stays on the existing Compose named volume. Build the application only after provisioning data and generating its report files and private environment files.

```powershell
docker compose -f compose.yaml -f compose.app.yaml config --quiet
docker compose -f compose.yaml -f compose.app.yaml build app
docker compose -f compose.yaml -f compose.app.yaml up -d --no-deps --no-build app
docker compose -f compose.yaml -f compose.app.yaml ps
docker inspect commerceiq_app --format '{{.State.Health.Status}}'
Invoke-WebRequest -UseBasicParsing http://127.0.0.1:8504/_stcore/health
```

Open http://127.0.0.1:8504 and verify all pages. App internal port is 8501. PostgreSQL is accessed using postgres:5432 on the Compose network, while host Windows connects via 127.0.0.1:5433.

```mermaid
flowchart LR
    B["Local browser"] -->|127.0.0.1:8504| A["App container - Streamlit:8501"]
    W["Windows dashboard and scripts"] -->|127.0.0.1:5433| D["PostgreSQL service:5432"]
    A -->|Compose network| D
    A --> M["MCP stdio child process"]
    M -->|Forward DB host/port| D
    F["Private env files and generated reports"] -->|Read-only mounts| A
    A --> L["Named log volume"]
    D --> V["Persistent database volume"]
    A -->|HTTPS| G["Gemini API - external"]
```

The accepted local image used python:3.13.2-slim, Linux amd64, user 10001:10001. Compose has no-new-privileges, drops capabilities, limits memory to 2 GB and CPU to 2, mounts credentials and reports read-only, and has a named writable log volume. It binds the host port to localhost; no remote access or authentication is configured.

First image build took approximately 362 seconds including command overhead (image build reported 360.8 s). A cached post-fix rebuild took 19.1 s and rebuild/restart together 32.48 s. The observed image content size was about 332 MB; Docker reported 1.53 GB disk usage. These are workstation observations, not service-level guarantees.

To stop just the app and preserve the database:

```powershell
docker compose -f compose.yaml -f compose.app.yaml stop app
```

Do not use `down -v` or delete volumes unless you expressly intend to remove stored data. Do not run destructive Docker cleanup on a shared machine.

## 5. Acceptance and regression

```powershell
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m compileall -q dashboard src
.\.venv\Scripts\python.exe -u -m src.validation.final_regression
```

The final regression invokes local checks, with zero live LLM calls in the recorded run. The 12/12 consolidated result retained 11 initial passing checks and reran only the corrected warehouse row-count check; a complete fresh rerun after the correction was not recorded. The application was subsequently visually accepted. The Docker image smoke test and pip check passed; the four MCP tools passed on Linux after forwarding DB host/port into the stdio subprocess. Live Gemini generation in Docker was not independently repeated.

Optional live evaluation:

```powershell
.\.venv\Scripts\python.exe -u -m src.ai.evaluate_live_llm
```

This runs 12 developer-authored questions against the external API. Review the outputs, limitations and provider charges; passing does not certify answer accuracy for all questions.

## 6. Release handoff and future updates

1. Review the five documentation files and confirm gitignore continues to exclude real credentials, raw data, binary models, individual predictions, private logs and incident snapshots.
2. Re-run the repository security scan and manually inspect all Git candidates. The developer recorded a subsequent 147-candidate scan with zero findings before final exclusions; repeat the scan for future changes. Do not commit raw bootstrap inspection text or secrets.
3. Confirm `.env.example` and `.env.ai.example` are placeholders only and are not ignored. Confirm the actual private files are ignored.
4. Resolve code/data licensing and review any evidence included in a public repository.
5. Verify a clean installation in an isolated environment before claiming one; review any future publication changes.

The source repository and `v1.0.0-rc.1` pre-release have been published. Public code hosting is distinct from public application hosting; the application remains locally validated only.

## Troubleshooting quick reference

| Symptom | Action |
|---|---|
| Bare pip references missing Python315 | Use the project virtual environment with python -m pip |
| Docker named pipe unavailable | Start Docker Desktop and wait for its Linux engine |
| Missing Python/SQL file | Check Test-Path; execute its creation step before running it |
| PowerShell reverse-history search prompt | Ctrl+C or Esc; paste commands without PS prompt markers |
| Incomplete key paste / invalid clipboard | Copy only the provider key, enter it locally; never echo it |
| Gemini HTTP 404 | Verify generation support for configured model, not just model-list success |
| HTTP 503 | Bounded retry is implemented; wait or retry later, not indefinitely |
| Windows MCP import error | Verify pywin32 in the venv; restart the server |
| Streamlit port unavailable | Stop the confirmed previous CommerceIQ process, or choose a different test port |
| Docker MCP SQL error while parent query succeeds | Ensure host and port overrides reach the MCP subprocess |
| Missing deployment report | Recreate evidence from actual acceptance outputs, not guessed results |
