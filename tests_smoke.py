# tools/test_ai.py
import os, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
sys.path.insert(0, str(SRC))

from actiz_analyzer import llm  # gebruikt dezelfde env-variabelen

def main():
    print("Endpoint:", os.getenv("AZURE_OPENAI_ENDPOINT"))
    print("Deployment:", os.getenv("AZURE_OPENAI_DEPLOYMENT"))
    print("API version:", os.getenv("OPENAI_API_VERSION"))
    try:
        txt = llm.summarize_change(
            "Oud: testzin voor healthcheck.",
            "Nieuw: testzin met miniwijziging.",
            heading_path="HEALTHCHECK",
            page="0"
        )
        if txt and txt.strip():
            print("✅ OK:", txt.strip())
            raise SystemExit(0)
        print("ℹ️ Geen antwoord. Controleer key/endpoint/deployment in .env.")
        raise SystemExit(2)
    except Exception as e:
        print("❌ Fout:", type(e).__name__, e)
        raise SystemExit(1)

if __name__ == "__main__":
    main()
