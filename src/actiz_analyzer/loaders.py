# loaders.py
from typing import Dict, Any, Tuple, List
from io import BytesIO
from pypdf import PdfReader
from docx import Document as DocxDocument
import re

# --------------------- Ruis/boilerplate filters ---------------------

NOISE_PATTERNS = [
    r"\[cite_start\]", r"\[cite_end\]", r"\[cite:[^\]]*\]",
    r"\[PAGE\s*\d+\]",                         # [PAGE 12]
    r"^\s*Pagina\s+\d+(\s+van\s+\d+)?\s*$",    # Pagina X (van Y)
    r"^\s*Versie\s*[:\w\.\- ]+\s*$",           # Versie ...
    r"^\s*Bijlage\s+\w+\s*$",                  # Bijlage A, B...
]

# bullets/opsommingen die vaak op losse regels staan
BULLET_LINE = re.compile(r"^\s*[-•·]\s*$")

def _normalize_newlines(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")

def _soft_dehyphen(text: str) -> str:
    # zet harde einden om, bv. "zorg-\nverlening" -> "zorgverlening"
    return re.sub(r"(\w)-\n(\w)", r"\1\2", text)

def _collapse_whitespace(text: str) -> str:
    t = re.sub(r"[ \t]+", " ", text)
    t = re.sub(r"\n{3,}", "\n\n", t)
    return t

def _strip_bullet_only_lines(text: str) -> str:
    lines = text.split("\n")
    cleaned = [ln for ln in lines if not BULLET_LINE.match(ln)]
    return "\n".join(cleaned)

def _remove_noise_regexes(text: str) -> str:
    t = text
    for pat in NOISE_PATTERNS:
        t = re.sub(pat, "", t, flags=re.IGNORECASE | re.MULTILINE)
    return t

def _remove_repeating_headers_footers(pages_text: List[str]) -> List[str]:
    """
    Heuristiek: verwijder regels die op >= 60% van de pagina's identiek voorkomen
    (typische headers/footers, paginatitels). Werkt line-based.
    """
    if len(pages_text) < 3:
        return pages_text

    # verzamel frequenties van begin- en eindregels
    start_counts: Dict[str, int] = {}
    end_counts: Dict[str, int] = {}
    for p in pages_text:
        lines = [ln.strip() for ln in _normalize_newlines(p).split("\n") if ln.strip()]
        if not lines:
            continue
        start_counts[lines[0]] = start_counts.get(lines[0], 0) + 1
        end_counts[lines[-1]] = end_counts.get(lines[-1], 0) + 1

    thresh = max(2, int(0.6 * len(pages_text)))  # ≥60% van de pagina's
    common_starts = {s for s, c in start_counts.items() if c >= thresh}
    common_ends = {s for s, c in end_counts.items() if c >= thresh}

    cleaned_pages = []
    for p in pages_text:
        lines = [ln for ln in _normalize_newlines(p).split("\n")]
        # strip header
        while lines and lines[0].strip() in common_starts:
            lines.pop(0)
        # strip footer
        while lines and lines[-1].strip() in common_ends:
            lines.pop()
        cleaned_pages.append("\n".join(lines))

    return cleaned_pages

def clean_text(text: str) -> str:
    t = _normalize_newlines(text)
    t = _soft_dehyphen(t)
    t = _remove_noise_regexes(t)
    t = _strip_bullet_only_lines(t)
    t = _collapse_whitespace(t)
    return t.strip()

# --------------------- Readers ---------------------

def _read_pdf(b: bytes) -> Tuple[str, Dict[str, Any]]:
    reader = PdfReader(BytesIO(b))
    pages_raw: List[str] = []
    page_offsets: List[int] = []
    acc_len = 0

    for i, page in enumerate(reader.pages, start=1):
        try:
            txt = page.extract_text() or ""
        except Exception:
            txt = ""  # fallback: sla de pagina niet over, maar leeg
        pages_raw.append(txt)

    # verwijder herhalende headers/footers
    pages_cleaned = _remove_repeating_headers_footers(pages_raw)
    # per pagina schoonmaken
    pages_cleaned = [clean_text(p) for p in pages_cleaned]

    # bouw 1 tekst met dubbele lege regel tussen pagina's + verzamel offsets
    joined_parts = []
    for p in pages_cleaned:
        page_offsets.append(acc_len)
        joined_parts.append(p)
        acc_len += len(p) + 2  # +2 voor de "\n\n" die we straks toevoegen
    raw = "\n\n".join(joined_parts)

    meta = {
        "pages": len(reader.pages),
        "page_offsets": page_offsets,  # index in 'text' waar elke pagina start
    }
    return raw, meta

def _read_docx(b: bytes) -> Tuple[str, Dict[str, Any]]:
    f = BytesIO(b)
    doc = DocxDocument(f)
    # combineer paragrafen; lege paragraaf -> lege regel
    paras = [p.text for p in doc.paragraphs]
    raw = "\n".join(paras)
    return clean_text(raw), {"paragraphs": len(paras)}

def load_document(file_bytes: bytes, filename: str) -> Dict[str, Any]:
    name = (filename or "").lower()
    if name.endswith(".pdf"):
        text, meta = _read_pdf(file_bytes)
        text = clean_text(text)  # extra pass na header/footer stripping
    elif name.endswith(".docx"):
        text, meta = _read_docx(file_bytes)
    else:
        raw = file_bytes.decode("utf-8", errors="ignore")
        text = clean_text(raw)
        meta = {}

    meta["filename"] = filename
    meta["length_chars"] = len(text)
    meta["length_words"] = len(text.split())
    return {"text": text, "meta": meta}
