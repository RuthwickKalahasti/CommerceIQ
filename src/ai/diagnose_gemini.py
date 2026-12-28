from getpass import getpass
from google import genai
from google.genai import errors
from dotenv import set_key
import re

key = getpass("Enter Gemini API key again: ").strip()

if not key:
    raise SystemExit("No API key entered.")

client = genai.Client(api_key=key)

try:
    models = list(client.models.list())

    set_key(".env.ai", "GEMINI_API_KEY", key)
    set_key(".env.ai", "AI_PROVIDER", "gemini")

    print("[PASS] API connection successful.")
    print("[PASS] API key saved locally.")

    print("\n=== AVAILABLE MODELS ===")

    for model in models:
        if "gemini" in (model.name or "").lower():
            print(model.name)

except errors.APIError as error:

    message = str(getattr(error, "message", "") or "")
    message = message.replace(key, "[REDACTED]")
    message = re.sub(r"AIza[A-Za-z0-9_-]+", "[REDACTED]", message)

    print("\n=== API ERROR DETAILS ===")
    print("HTTP code:", getattr(error, "code", "Unknown"))
    print("Status:", getattr(error, "status", "Unknown"))
    print("Message:", message)

except Exception as error:

    print("Unexpected error:", type(error).__name__)

finally:
    client.close()
