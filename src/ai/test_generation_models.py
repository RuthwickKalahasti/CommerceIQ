from dotenv import dotenv_values, set_key
from pathlib import Path
from datetime import datetime, timezone
import requests
import json
import time

config = dotenv_values(".env.ai")
key = config.get("GEMINI_API_KEY")

if not key:
    raise SystemExit("API key missing.")

BASE = "https://generativelanguage.googleapis.com/v1beta"

headers = {
    "x-goog-api-key": key,
    "Content-Type": "application/json"
}

candidates = [
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
    "gemini-3.5-flash",
    "gemini-2.5-flash"
]

payload = {
    "contents": [
        {
            "parts": [
                {"text": "Reply with exactly: READY"}
            ]
        }
    ],
    "generationConfig": {
        "maxOutputTokens": 128
    }
}

results = []

for model in candidates:

    print(f"\nTesting: {model}")

    start = time.perf_counter()

    try:

        response = requests.post(
            f"{BASE}/models/{model}:generateContent",
            headers=headers,
            json=payload,
            timeout=30,
            allow_redirects=False
        )

        print("HTTP status:", response.status_code)

        result = {
            "model": model,
            "http_status": response.status_code,
            "execution_seconds": round(
                time.perf_counter() - start, 3
            )
        }

        results.append(result)

        if response.status_code == 200:

            data = response.json()

            parts = (
                data.get("candidates", [{}])[0]
                .get("content", {})
                .get("parts", [])
            )

            answer = " ".join(
                part.get("text", "")
                for part in parts
                if not part.get("thought", False)
            ).strip()

            print("Model response:", answer)

            if answer:

                set_key(".env.ai", "AI_MODEL", model)

                print("[PASS] Working model selected:", model)
                print("[PASS] Model configuration saved.")

                break

        else:

            try:
                error = response.json().get("error", {})
                print("Status:", error.get("status"))
                message = str(error.get("message", ""))
                print("Message:", message.replace(key, "[REDACTED]")[:500])
            except ValueError:
                print("Non-JSON error response.")

            if response.status_code in (401, 403, 429):
                print("Stopping to investigate access or quota.")
                break

    except requests.RequestException as error:

        print("Network error:", type(error).__name__)
        break

Path("reports/ai/model_connectivity_tests.json").write_text(
    json.dumps({
        "executed_at": datetime.now(timezone.utc).isoformat(),
        "results": results
    }, indent=2),
    encoding="utf-8"
)

print("\nMODEL CONNECTIVITY TEST COMPLETED.")
