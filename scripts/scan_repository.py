from pathlib import Path
from datetime import datetime, timezone
from dotenv import dotenv_values
import subprocess
import re
import json

ROOT = Path.cwd()
REPORT = ROOT / "reports/release"
REPORT.mkdir(parents=True, exist_ok=True)

raw = subprocess.check_output([
    "git", "ls-files",
    "--cached", "--others",
    "--exclude-standard", "-z"
])

files = sorted(set(
    x.decode("utf-8")
    for x in raw.split(b"\x00")
    if x
))

# Load actual secret values for local comparison.
# Values are never printed or written to reports.

secrets = {}

for env_name in [".env", ".env.ai"]:

    env_path = ROOT / env_name

    if env_path.exists():

        for key, value in dotenv_values(env_path).items():

            if (
                value
                and len(value) >= 8
                and any(
                    word in key.upper()
                    for word in [
                        "PASSWORD", "SECRET",
                        "TOKEN", "API_KEY"
                    ]
                )
            ):
                secrets[key] = value

patterns = {
    "google_api_key": r"AIza[0-9A-Za-z_-]{35}",
    "openai_api_key": r"sk-[A-Za-z0-9_-]{20,}",
    "github_token": r"(?:ghp_|gho_|github_pat_)[A-Za-z0-9_]{20,}",
    "aws_access_key": r"(?:AKIA|ASIA)[A-Z0-9]{16}",
    "private_key": r"-----BEGIN (?:RSA |EC |OPENSSH |ENCRYPTED )?PRIVATE KEY-----",
    "database_url_credentials": r"postgres(?:ql)?(?:\+\w+)?://[^:\s/]+:[^@\s]+@"
}

findings = []
large_files = []
skipped_files = []
review_files = []
scanned = 0

for name in files:

    path = ROOT / name

    if not path.is_file():
        continue

    filename = path.name.lower()

    if (
        filename == ".env"
        or (
            filename.startswith(".env.")
            and not filename.endswith(".example")
        )
        or filename in {"secrets.toml", "kaggle.json"}
        or path.suffix.lower() in {
            ".pem", ".key", ".joblib",
            ".pkl", ".pickle", ".parquet"
        }
    ):
        findings.append({
            "file": name,
            "category": "sensitive_filename"
        })

    size = path.stat().st_size

    if size > 5 * 1024 * 1024:
        large_files.append({
            "file": name,
            "size_bytes": size
        })

    if name.startswith("reports/"):
        review_files.append(name)

    if size > 10 * 1024 * 1024:
        skipped_files.append({
            "file": name,
            "reason": "size_limit"
        })
        continue

    try:
        content = path.read_text(encoding="utf-8-sig")

    except (UnicodeError, OSError):
        skipped_files.append({
            "file": name,
            "reason": "non_text_or_unreadable"
        })
        continue

    scanned += 1

    for key, secret in secrets.items():

        if secret in content:
            findings.append({
                "file": name,
                "category": "actual_secret_value_match",
                "variable": key
            })

    for category, pattern in patterns.items():

        matches = list(re.finditer(pattern, content))

        if matches:
            findings.append({
                "file": name,
                "category": category,
                "match_count": len(matches)
            })

metadata = {
    "executed_at": datetime.now(timezone.utc).isoformat(),
    "git_candidate_files": len(files),
    "text_files_scanned": scanned,
    "local_secret_variables_checked": len(secrets),
    "potential_security_findings": findings,
    "large_files": large_files,
    "skipped_files": skipped_files,
    "generated_reports_requiring_review": review_files,
    "credential_values_printed": False,
    "git_commit_created": False,
    "git_push_performed": False
}

(REPORT / "repository_security_scan.json").write_text(
    json.dumps(metadata, indent=2),
    encoding="utf-8"
)

print("\n=== SECURITY SCAN SUMMARY ===")
print("Git candidate files:", len(files))
print("Text files scanned:", scanned)
print("Actual secret variables checked:", len(secrets))
print("Potential findings:", len(findings))
print("Large files:", len(large_files))
print("Skipped files:", len(skipped_files))
print("Generated reports:", len(review_files))

print("\n=== POTENTIAL SECURITY FINDINGS ===")
print(json.dumps(findings, indent=2))

print("\n=== LARGE FILES ===")
print(json.dumps(large_files, indent=2))

print("\n=== SKIPPED FILES ===")
print(json.dumps(skipped_files, indent=2))

print("\n=== GENERATED REPORTS ===")
for name in review_files:
    print(name)

print("\nSECURITY SCAN COMPLETED.")
