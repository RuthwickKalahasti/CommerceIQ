param(
    [ValidateSet("Check", "Fresh")]
    [string]$Mode = "Check",

    [switch]$LaunchDocker
)

$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

$Python = Join-Path $Root ".venv\Scripts\python.exe"

function Invoke-Checked {
    param(
        [string]$Executable,
        [string[]]$Arguments
    )

    & $Executable @Arguments

    if ($LASTEXITCODE -ne 0) {
        throw "Command failed: $Executable $($Arguments -join ' ')"
    }
}

function Invoke-Module {
    param([string]$Module)

    Write-Host "`n=== $Module ===" -ForegroundColor Cyan

    Invoke-Checked -Executable $Python `
        -Arguments @("-m", $Module)
}

Write-Host "`n=== COMMERCEIQ BOOTSTRAP ==="
Write-Host "Mode: $Mode"
Write-Host "Project: $Root"

Get-Command python -ErrorAction Stop | Out-Null
Get-Command docker -ErrorAction Stop | Out-Null

Invoke-Checked -Executable "python" `
    -Arguments @("--version")

Invoke-Checked -Executable "docker" `
    -Arguments @("compose", "version")

Invoke-Checked -Executable "docker" `
    -Arguments @("info", "--format", "{{.ServerVersion}}")

if ($Mode -eq "Check") {

    foreach ($file in @(
        ".env",
        ".env.ai",
        "requirements.txt",
        "compose.yaml",
        "compose.app.yaml",
        "Dockerfile"
    )) {
        if (-not (Test-Path $file)) {
            throw "Missing required file: $file"
        }

        Write-Host "[PASS] $file exists"
    }

    if (-not (Test-Path $Python)) {
        throw "Python virtual environment missing."
    }

    Invoke-Checked -Executable $Python `
        -Arguments @("-m", "pip", "check")

    Invoke-Checked -Executable "docker" `
        -Arguments @(
            "compose",
            "-f", "compose.yaml",
            "-f", "compose.app.yaml",
            "config", "--quiet"
        )

    Invoke-Module "src.database.connection"

    Write-Host "`n[PASS] EXISTING INSTALLATION CHECK COMPLETED."
    Write-Host "No warehouse rebuild or credential changes performed."

    exit 0
}

# Fresh installations only.
# Refuse to overwrite an existing local environment.

if ((Test-Path ".env") -or (Test-Path ".env.ai")) {
    throw "Existing configuration detected. Use Check mode."
}

$containers = @(
    & docker ps -a --format "{{.Names}}"
)

if ($LASTEXITCODE -ne 0) {
    throw "Unable to inspect Docker containers."
}

if (
    ($containers -contains "commerceiq_postgres") -or
    ($containers -contains "commerceiq_app")
) {
    throw "Existing CommerceIQ containers detected."
}

$volumes = @(
    & docker volume ls --format "{{.Name}}"
)

if ($LASTEXITCODE -ne 0) {
    throw "Unable to inspect Docker volumes."
}

if ($volumes -contains "commerceiq_commerceiq_data") {
    throw "Existing CommerceIQ database volume detected."
}

$directories = @(
    "data/raw",
    "data/processed",
    "data/reference",
    "reports",
    "reports/ai",
    "reports/ml",
    "reports/release",
    "logs",
    "models"
)

foreach ($directory in $directories) {
    New-Item -ItemType Directory `
        -Path $directory -Force | Out-Null
}

if (-not (Test-Path $Python)) {
    Invoke-Checked -Executable "python" `
        -Arguments @("-m", "venv", ".venv")
}

Invoke-Checked -Executable $Python `
    -Arguments @("-m", "pip", "install", "--upgrade", "pip")

Invoke-Checked -Executable $Python `
    -Arguments @("-m", "pip", "install", "-r", "requirements.txt")

Invoke-Checked -Executable $Python `
    -Arguments @("-m", "pip", "check")

# Generate a random local database password.
# Never print the generated password.

$EnvCode = @"
from pathlib import Path
import secrets

path = Path('.env')

with path.open('x', encoding='utf-8') as f:
    f.write(
        'POSTGRES_USER=commerceiq\n'
        'POSTGRES_PASSWORD=' + secrets.token_hex(24) + '\n'
        'POSTGRES_DB=commerceiq\n'
        'POSTGRES_HOST=127.0.0.1\n'
        'POSTGRES_PORT=5433\n'
    )

print('[PASS] Local database configuration created')
"@

Invoke-Checked -Executable $Python `
    -Arguments @("-c", $EnvCode)

Invoke-Checked -Executable "docker" `
    -Arguments @(
        "compose", "up", "-d",
        "--wait", "--wait-timeout", "120",
        "postgres"
    )

$pipeline = @(
    "src.database.connection",
    "src.ingestion.download_data",
    "src.validation.profile_data",
    "src.transformation.transform_data",
    "src.validation.validate_data",
    "src.database.load_warehouse",
    "src.database.build_gold",
    "src.analytics.build_analytics",
    "src.analytics.build_advanced_analytics",
    "src.ml.profile_ml_data",
    "src.ml.sales_forecasting",
    "src.ml.anomaly_detection",
    "src.ml.delivery_risk",
    "src.ai.setup_ai_database",
    "src.ai.discover_schema",
    "src.ai.build_knowledge_base",
    "src.ai.test_sql_guardrails",
    "src.ai.test_final_security",
    "src.ai.test_mcp"
)

foreach ($module in $pipeline) {
    Invoke-Module $module
}

Write-Host "`n[PASS] FRESH INSTALLATION PIPELINE COMPLETED."

Write-Host "Configure GEMINI_API_KEY and AI_MODEL in .env.ai"
Write-Host "before using the live AI Assistant."

if ($LaunchDocker) {

    Invoke-Checked -Executable "docker" `
        -Arguments @(
            "compose",
            "-f", "compose.yaml",
            "-f", "compose.app.yaml",
            "up", "-d", "--build"
        )

    Write-Host "Docker dashboard: http://127.0.0.1:8504"

} else {

    Write-Host "Start the Windows dashboard using:"
    Write-Host ".\.venv\Scripts\python.exe -m streamlit run dashboard/app.py"
}
