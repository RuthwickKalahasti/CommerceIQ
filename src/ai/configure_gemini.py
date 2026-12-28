from getpass import getpass
from dotenv import set_key
from google import genai

key = getpass("Enter Gemini API key: ").strip()

if not key:
    raise SystemExit("No API key entered.")

client = genai.Client(api_key=key)

try:
    models = list(client.models.list())
except Exception as error:
    print("Connection failed:", type(error).__name__)
    raise SystemExit(1)
finally:
    client.close()

set_key(".env.ai", "GEMINI_API_KEY", key)
set_key(".env.ai", "AI_PROVIDER", "gemini")

print("[PASS] Gemini API connected.")
print("[PASS] API key saved locally.")

print("\n=== AVAILABLE MODELS ===")

for model in models:
    if "gemini" in (model.name or "").lower():
        print(model.name)

print("\nCONFIGURATION COMPLETED.")
