
"""
extract.py — Tekstextractie & structuur.
- Probeert eerst pypdf.
- Als tekstdekking laag is, kan (optioneel) Azure Document Intelligence worden aangeroepen.
- Retourneert blokken met tekst, pagina, (optioneel) bbox en heading_path (indien gedetecteerd).
"""
from __future__ import annotations
from typing import List, Dict, Any, Tuple, Optional
from io import BytesIO
from pypdf import PdfReader
import re
import os

# --- helpers ---

def _normalize_newlines(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")

def _split_blocks(text: str) -> List[str]:
    """
    Eenvoudige alinea-split: 2+ newlines.
    """
    parts = [p.strip() for p in re.split(r"\n{2,}", text) if p.strip()]
    return parts

def _guess_headings(lines: List[str]) -> List[Tuple[int, str]]:
    HEADING_PAT = re.compile(
        r"^\s*((?:\d+(?:\.\d+)*\s+)|(?:hoofdstuk\s+\d+\s*[:\-]\s*)|(?:paragraaf\s+\d+\s*[:\-]\s*)).{0,200}$",
        flags=re.IGNORECASE,
    )
    idx = []
    pos = 0
    for ln in lines:
        if HEADING_PAT.match(ln.strip()):
            idx.append((pos, ln.strip()))
        pos += len(ln) + 1
    return idx

def _heading_for_offset(offset: int, headings_idx: List[Tuple[int, str]]) -> Optional[str]:
    prev = None
    for pos, h in headings_idx:
        if pos <= offset:
            prev = h
        else:
            break
    return prev

# --- main API ---

def extract_from_pdf_bytes(b: bytes) -> Dict[str, Any]:
    reader = PdfReader(BytesIO(b))
    pages = []
    total_chars = 0
    for i, page in enumerate(reader.pages, start=1):
        try:
            txt = page.extract_text() or ""
        except Exception:
            txt = ""
        txt = _normalize_newlines(txt)
        pages.append({"page": i, "text": txt})
        total_chars += len(txt)

    coverage = total_chars / max(1, len(reader.pages))
    result: Dict[str, Any] = {
        "pages": len(reader.pages),
        "avg_chars_per_page": coverage,
        "blocks": [],  # elke block: {text, page, heading_path}
        "meta": {"source": "pypdf"}
    }

    # fallback signaal: weinig tekst -> later Azure DI
    low_text = coverage < 400  # vuistregel; af te stemmen
    full_text = "\n\n".join(p["text"] for p in pages)
    lines = full_text.split("\n")
    headings_idx = _guess_headings(lines)

    # offsets benaderen
    pos = 0
    page_breaks = []
    acc = 0
    full_by_page = []
    for p in pages:
        full_by_page.append(p["text"])
    page_offsets = []
    cur = 0
    for t in full_by_page:
        page_offsets.append(cur)
        cur += len(t) + 2

    # blocks bouwen
    combined = "\n\n".join(full_by_page)
    blocks = _split_blocks(combined)
    # schat page bij benadering op basis van offset
    def page_for_offset(off: int) -> int:
        page = 1
        for i, start in enumerate(page_offsets):
            if off >= start:
                page = i + 1
            else:
                break
        return page

    # loop door blocks en bepaal heading_path (alleen de dichtstbijzijnde heading)
    pos = 0
    for blk in blocks:
        start = combined.find(blk, pos)
        if start == -1:
            start = pos
        pos = start + len(blk)
        page = page_for_offset(start)
        heading = _heading_for_offset(start, headings_idx)
        result["blocks"].append({
            "text": blk,
            "page": page,
            "heading_path": heading or None,
        })

    result["meta"]["low_text"] = low_text
    return result

# NOTE: Voor Azure Document Intelligence integratie kan hier een functie
# extract_via_azure_di(b: bytes) worden toegevoegd. Nu nog optioneel/stub.
