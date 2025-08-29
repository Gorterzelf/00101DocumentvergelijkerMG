"""
vision_compare.py – baseline visiespiegeling zonder LLM

Wat het doet:
- Thema's (met optionele synoniemen) matchen via simpele keyword-zoekactie.
- Telt hits in document vs. visie.
- Berekent een 'coverage' en 'afwijking' (document mist vs. visie of omgekeerd).
- Extra: geeft korte voorbeeldsnippets (context) terug.
"""

from __future__ import annotations
from typing import Dict, Any, List, Iterable, Tuple
import re

DEFAULT_THEMES: List[Dict[str, Any]] = [
    {"label": "Doel en reikwijdte", "keywords": ["doel", "reikwijdte", "scope"]},
    {"label": "Impact op zorgpraktijk", "keywords": ["zorgpraktijk", "praktijk", "impact"]},
    {"label": "Financiële implicaties", "keywords": ["financieel", "budget", "kosten", "bekostiging"]},
    {"label": "Samenwerking & governance", "keywords": ["samenwerking", "governance", "sturing", "verantwoordelijkheid"]},
    {"label": "Privacy & compliance", "keywords": ["privacy", "avg", "compliance", "wetgeving"]},
    {"label": "Implementatie en fasering", "keywords": ["implementatie", "fasering", "stappenplan", "planning"]},
    {"label": "Monitoring en evaluatie", "keywords": ["monitoring", "evaluatie", "indicatoren", "meting"]},
]


def _build_regex(keywords: Iterable[str]) -> re.Pattern:
    escaped = [re.escape(k) for k in keywords if k]
    pattern = r"\b(" + "|".join(escaped) + r")\b"
    return re.compile(pattern, flags=re.IGNORECASE)


def _find_hits(pattern: re.Pattern, text: str) -> List[Tuple[int, int]]:
    """Return list of (start, end) indexen voor matches."""
    return [(m.start(), m.end()) for m in pattern.finditer(text or "")]


def _snippet(text: str, start: int, end: int, window: int = 120) -> str:
    a = max(0, start - window)
    b = min(len(text), end + window)
    snippet = text[a:b].replace("\n", " ")
    return snippet


def compare_with_vision(
    doc_text: str,
    vision_text: str,
    themes: List[Dict[str, Any]] | None = None,
) -> Dict[str, Any]:
    """
    Baseline visiespiegeling:
    - tel hits per thema in document en visie
    - afwijking = -1 (ontbreekt in document), 0 (OK/ambigue), 1 (niet in visie)
    """
    themes = themes or DEFAULT_THEMES
    res: List[Dict[str, Any]] = []

    for theme in themes:
        label = theme.get("label") or str(theme)
        words = theme.get("keywords") or [label]

        pattern = _build_regex(words)
        doc_hits = _find_hits(pattern, doc_text or "")
        vis_hits = _find_hits(pattern, vision_text or "")

        deviation = 0
        if not doc_hits and vis_hits:
            deviation = -1
        elif doc_hits and not vis_hits:
            deviation = 1

        # korte voorbeelden (max 3)
        doc_samples = [_snippet(doc_text, s, e) for (s, e) in doc_hits[:3]]
        vis_samples = [_snippet(vision_text, s, e) for (s, e) in vis_hits[:3]]

        res.append({
            "thema": label,
            "keywords": ", ".join(words),
            "doc_hits": len(doc_hits),
            "visie_hits": len(vis_hits),
            "afwijking": deviation,  # -1 mist in doc; 1 niet in visie; 0 ok/onduidelijk
            "doc_snippets": doc_samples,
            "visie_snippets": vis_samples,
        })

    # eenvoudige totaalscore (hoeveel thema's hebben >=1 hit in beide?)
    covered_both = sum(1 for r in res if r["doc_hits"] > 0 and r["visie_hits"] > 0)
    coverage_ratio = covered_both / max(1, len(res))

    return {
        "themes": res,
        "coverage_ratio": round(coverage_ratio, 3),
        "total_themes": len(res),
    }
