from getpass import getpass
from dotenv import set_key
import requests
import re
import os

key = getpass("Enter Gemini API key: ").strip()

if not key:
    raise SystemExit("No API key entered.")

print("\n=== LOCAL CONFIGURATION ===")
print("Key length:", len(key))
print("Contains whitespace:", any(c.isspace() for c in key))

for name in [
    "HTTP_PROXY",
    "HTTPS_PROXY",
    "ALL_PROXY",
    "GOOGLE_GEMINI_BASE_URL",
    "GOOGLE_GENAI_USE_VERTEXAI"
]:
    print(name, ":", "SET" if os.getenv(name) else "NOT SET")

print("\n=== DIRECT GEMINI REST API TEST ===")

url = "https://generativelanguage.googleapis.com/v1beta/models"

try:
    response = requests.get(
        url,
        headers={"x-goog-api-key": key},
        timeout=30,
        allow_redirects=False
    )

    print("HTTP status:", response.status_code)
    print("Content type:", response.headers.get("Content-Type"))

    if response.status_code == 200:

        data = response.json()

        print("[PASS] Direct API connection successful.")

        for model in data.get("models", []):
            if "generateContent" in model.get(
                "supportedGenerationMethods", []
            ):
                print(model["name"])

        set_key(".env.ai", "GEMINI_API_KEY", key)
        set_key(".env.ai", "AI_PROVIDER", "gemini")

        print("[PASS] API key saved locally.")

    else:

        message = response.text.replace(key, "[REDACTED]")
        message = re.sub(
            r"AIza[A-Za-z0-9_-]+",
            "[REDACTED]",
            message
        )

        print("Response:", message[:1500])

except requests.RequestException as error:

    print("Network error:", type(error).__name__)
