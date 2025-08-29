
"""
llm.py — Azure OpenAI helpers (optioneel).
- summarize_change: korte bullet voor tabel
- polish_advice: toon/taalpolish voor advies sectie
"""
from __future__ import annotations
from typing import Optional, Dict, Any
import os, json, time
import hashlib
import requests

API_KEY = os.getenv("AZURE_OPENAI_API_KEY")
ENDPOINT = os.getenv("AZURE_OPENAI_ENDPOINT")
API_VERSION = os.getenv("OPENAI_API_VERSION", "2024-02-15-preview")
DEPLOYMENT = os.getenv("AZURE_OPENAI_DEPLOYMENT", "gpt-4o")

CACHE: Dict[str, str] = {}

def _cache_key(payload: Dict[str, Any]) -> str:
    return hashlib.sha1(json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()

def _chat(messages, max_tokens=300) -> Optional[str]:
    if not (API_KEY and ENDPOINT and DEPLOYMENT):
        return None
    url = f"{ENDPOINT}/openai/deployments/{DEPLOYMENT}/chat/completions?api-version={API_VERSION}"
    headers = {"api-key": API_KEY, "Content-Type": "application/json"}
    payload = {"messages": messages, "max_tokens": max_tokens, "temperature": 0.2}
    key = _cache_key(payload)
    if key in CACHE:
        return CACHE[key]
    resp = requests.post(url, headers=headers, json=payload, timeout=60)
    resp.raise_for_status()
    data = resp.json()
    text = data["choices"][0]["message"]["content"]
    CACHE[key] = text
    return text

def summarize_change(old_snip: str, new_snip: str, heading_path: str = "", page: str = "") -> Optional[str]:
    sys_prompt = (
        "Je bent een redacteur bij ActiZ. Vat een wijziging compact samen in 1 zin, "
        "neutraal, handelingsgericht als dat kan. Geen overbodige woorden."
    )
    user = f"Heading: {heading_path} (p.{page})\nOud: {old_snip}\nNieuw: {new_snip}"
    return _chat([{"role":"system","content":sys_prompt},{"role":"user","content":user}], max_tokens=100)

def polish_advice(markdown: str) -> Optional[str]:
    sys_prompt = (
        "Je bent een eindredacteur bij ActiZ. Polijst de tekst in dezelfde opbouw, "
        "korte zinnen, helder Nederlands, geen marketingtaal."
    )
    return _chat([{"role":"system","content":sys_prompt},{"role":"user","content":markdown}], max_tokens=600)
    
# --- Health check helpers ---

def azure_openai_config_ok() -> tuple[bool, str]:
    """
    Controleert of ENV-variabelen aanwezig zijn.
    """
    missing = []
    if not API_KEY: missing.append("AZURE_OPENAI_API_KEY")
    if not ENDPOINT: missing.append("AZURE_OPENAI_ENDPOINT")
    if not DEPLOYMENT: missing.append("AZURE_OPENAI_DEPLOYMENT")
    if not API_VERSION: missing.append("OPENAI_API_VERSION")
    if missing:
        return False, "Ontbrekende configuratie: " + ", ".join(missing)
    return True, ""

def ping_azure_openai(timeout: int = 8) -> tuple[bool, str]:
    """
    Doet een lichte testcall; geeft (ok, reason) terug.
    - Geen exceptions meer naar boven: we vangen ze en geven reden terug.
    - Resultaat wordt gecached in-memory.
    """
    ok, reason = azure_openai_config_ok()
    if not ok:
        return False, reason

    try:
        url = f"{ENDPOINT.rstrip('/')}/openai/deployments/{DEPLOYMENT}/chat/completions?api-version={API_VERSION}"
        headers = {"api-key": API_KEY, "Content-Type": "application/json"}
        payload = {
            "messages": [
                {"role": "system", "content": "Health check: antwoord met OK."},
                {"role": "user", "content": "OK?"}
            ],
            "max_tokens": 4,
            "temperature": 0.0
        }
        resp = requests.post(url, headers=headers, json=payload, timeout=timeout)
        if resp.status_code == 200:
            return True, ""
        return False, f"HTTP {resp.status_code}: {resp.text[:180]}"
    except Exception as e:
        return False, f"{type(e).__name__}: {e}"

