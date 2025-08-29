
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
