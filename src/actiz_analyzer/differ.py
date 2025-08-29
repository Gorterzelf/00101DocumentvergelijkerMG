"""
differ.py – versievergelijking met alinea-verplaatsingsdetectie,
paginanummers en hoofdstuk/paragraaf-context.

Gebruik vanuit de app:
diff = compare_texts(
    old_doc["text"], new_doc["text"],
    old_meta=old_doc.get("meta"), new_meta=new_doc.get("meta"),
    move_threshold=0.90, change_threshold=0.75,
)
"""

from __future__ import annotations

from typing import Dict, Any, List, Tuple, Optional
import difflib
import hashlib
import re

# -----------------------------------------------------------------------------
# Helpers: splitting, normalization, hashing
# -----------------------------------------------------------------------------

_NORM_WS = re.compile(r"\s+")
HEADING_PAT = re.compile(
    r"^\s*((?:\d+(?:\.\d+)*\s+)|(?:hoofdstuk\s+\d+\s*[:\-]\s*)|(?:paragraaf\s+\d+\s*[:\-]\s*)).{0,200}$",
    flags=re.IGNORECASE,
)


def _normalize_newlines(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _split_paragraphs_with_offsets(text: str) -> Tuple[List[str], List[int]]:
    """
    Split op 2+ newlines (lege regel).
    Retourneert alinea’s + de start-offset (char index) van elke alinea in de originele tekst.
    """
    t = _normalize_newlines(text)
    parts: List[str] = []
    starts: List[int] = []

    last = 0
    for m in re.finditer(r"\n{2,}", t):
        block = t[last:m.start()].strip()
        if block:
            parts.append(block)
            starts.append(last + (0 if t[last].strip() else 0))
        last = m.end()

    tail = t[last:].strip()
    if tail:
        parts.append(tail)
        starts.append(last + (0 if last < len(t) and t[last].strip() else 0))

    return parts, starts


def _normalize(p: str) -> str:
    p = p.lower().strip()
    p = _NORM_WS.sub(" ", p)
    return p


def _hash_norm(p: str) -> str:
    norm = _normalize(p).encode("utf-8", errors="ignore")
    return hashlib.sha1(norm).hexdigest()


def _similar(a: str, b: str) -> float:
    return difflib.SequenceMatcher(None, _normalize(a), _normalize(b)).ratio()


# -----------------------------------------------------------------------------
# Helpers: pagina- en heading-bepaling
# -----------------------------------------------------------------------------

def _page_for_offset(offset: int, page_offsets: Optional[List[int]]) -> Optional[int]:
    """
    Bepaal pagina (1-indexed) voor een char-offset o.b.v. page_offsets
    (startindex per pagina). page_offsets kan None zijn.
    """
    if not page_offsets:
        return None
    page = 1
    for i, start in enumerate(page_offsets):
        if offset >= start:
            page = i + 1
        else:
            break
    return page


def _headings_index(text: str) -> List[Tuple[int, str]]:
    """
    Bouw een index van (char_pos, heading_tekst) voor regels die lijken op een
    hoofdstuk/paragraafkop. Wordt gebruikt om per alinea de 'dichtsbijzijnde
    vorige' heading te vinden.
    """
    idx: List[Tuple[int, str]] = []
    t = _normalize_newlines(text)
    pos = 0
    for line in t.split("\n"):
        if HEADING_PAT.match(line.strip()):
            idx.append((pos, line.strip()))
        pos += len(line) + 1  # +1 voor newline
    return idx


def _heading_for_offset(offset: int, headings_idx: List[Tuple[int, str]]) -> Optional[str]:
    if not headings_idx:
        return None
    prev = None
    for pos, h in headings_idx:
        if pos <= offset:
            prev = h
        else:
            break
    return prev


# -----------------------------------------------------------------------------
# Kern: classificatie
# -----------------------------------------------------------------------------

def _classify_paragraphs(
    old_paras: List[str],
    new_paras: List[str],
    old_offsets: List[int],
    new_offsets: List[int],
    old_pages: Optional[List[int]] = None,
    new_pages: Optional[List[int]] = None,
    old_headings_idx: Optional[List[Tuple[int, str]]] = None,
    new_headings_idx: Optional[List[Tuple[int, str]]] = None,
    move_threshold: float = 0.92,
    change_threshold: float = 0.75,
) -> Dict[str, List[Dict[str, Any]]]:
    """
    Classificeer alinea's:
      - 'unchanged': exacte match, zelfde index
      - 'moved'    : exacte of bijna-exacte match, andere index
      - 'changed'  : fuzzy match > change_threshold
      - 'added'    : nieuw zonder match
      - 'removed'  : oud zonder match
    Verrijkt elke hit met pagina- en heading-info (indien beschikbaar).
    """
    result = {k: [] for k in ["unchanged", "moved", "changed", "added", "removed"]}

    old_hashes = [_hash_norm(p) for p in old_paras]
    new_hashes = [_hash_norm(p) for p in new_paras]

    old_index_by_hash: Dict[str, List[int]] = {}
    new_index_by_hash: Dict[str, List[int]] = {}
    for i, h in enumerate(old_hashes):
        old_index_by_hash.setdefault(h, []).append(i)
    for j, h in enumerate(new_hashes):
        new_index_by_hash.setdefault(h, []).append(j)

    matched_old = set()
    matched_new = set()

    # 1) Exacte matches (unchanged / moved)
    for h, j_list in new_index_by_hash.items():
        if h not in old_index_by_hash:
            continue
        for j in j_list:
            candidates = [i for i in old_index_by_hash[h] if i not in matched_old]
            if not candidates:
                continue
            i = min(candidates, key=lambda x: abs(x - j))
            matched_old.add(i)
            matched_new.add(j)
            dist = abs(i - j)

            old_off = old_offsets[i]
            new_off = new_offsets[j]
            old_page = _page_for_offset(old_off, old_pages)
            new_page = _page_for_offset(new_off, new_pages)
            old_head = _heading_for_offset(old_off, old_headings_idx or [])
            new_head = _heading_for_offset(new_off, new_headings_idx or [])

            category = "unchanged" if i == j else "moved"
            result[category].append(
                {
                    "old_index": i,
                    "new_index": j,
                    "excerpt": new_paras[j][:240].replace("\n", " "),
                    "distance": dist,
                    "similarity": 1.0,
                    "old_page": old_page,
                    "new_page": new_page,
                    "old_heading": old_head,
                    "new_heading": new_head,
                }
            )

    # 2) Fuzzy: eerst 'moved' (hoge similariteit), dan 'changed'
    for j, new_p in enumerate(new_paras):
        if j in matched_new:
            continue
        best_i, best_score = None, 0.0
        for i, old_p in enumerate(old_paras):
            if i in matched_old:
                continue
            s = _similar(old_p, new_p)
            if s > best_score:
                best_score, best_i = s, i
        if best_i is None:
            continue

        old_off = old_offsets[best_i]
        new_off = new_offsets[j]
        old_page = _page_for_offset(old_off, old_pages)
        new_page = _page_for_offset(new_off, new_pages)
        old_head = _heading_for_offset(old_off, old_headings_idx or [])
        new_head = _heading_for_offset(new_off, new_headings_idx or [])

        if best_score >= move_threshold and best_i != j:
            matched_old.add(best_i)
            matched_new.add(j)
            result["moved"].append(
                {
                    "old_index": best_i,
                    "new_index": j,
                    "excerpt": new_p[:240].replace("\n", " "),
                    "similarity": round(best_score, 3),
                    "distance": abs(best_i - j),
                    "old_page": old_page,
                    "new_page": new_page,
                    "old_heading": old_head,
                    "new_heading": new_head,
                }
            )
        elif best_score >= change_threshold:
            matched_old.add(best_i)
            matched_new.add(j)
            result["changed"].append(
                {
                    "old_index": best_i,
                    "new_index": j,
                    "similarity": round(best_score, 3),
                    "old_excerpt": old_paras[best_i][:180].replace("\n", " "),
                    "new_excerpt": new_p[:180].replace("\n", " "),
                    "old_page": old_page,
                    "new_page": new_page,
                    "old_heading": old_head,
                    "new_heading": new_head,
                }
            )

    # 3) Overig: added/removed
    for j, p in enumerate(new_paras):
        if j not in matched_new:
            new_off = new_offsets[j]
            result["added"].append(
                {
                    "new_index": j,
                    "excerpt": p[:180].replace("\n", " "),
                    "new_page": _page_for_offset(new_off, new_pages),
                    "new_heading": _heading_for_offset(new_off, new_headings_idx or []),
                }
            )
    for i, p in enumerate(old_paras):
        if i not in matched_old:
            old_off = old_offsets[i]
            result["removed"].append(
                {
                    "old_index": i,
                    "excerpt": p[:180].replace("\n", " "),
                    "old_page": _page_for_offset(old_off, old_pages),
                    "old_heading": _heading_for_offset(old_off, old_headings_idx or []),
                }
            )

    # Sorteer moved op grootste verplaatsing (politieke relevantie)
    result["moved"].sort(key=lambda x: x.get("distance", 0), reverse=True)

    return result


# -----------------------------------------------------------------------------
# Publieke API
# -----------------------------------------------------------------------------

def compare_texts(
    old_text: str,
    new_text: str,
    old_meta: Optional[Dict[str, Any]] = None,
    new_meta: Optional[Dict[str, Any]] = None,
    move_threshold: float = 0.92,
    change_threshold: float = 0.75,
) -> Dict[str, Any]:
    """
    Vergelijk twee teksten:
      - Statistieken (woorden/tekens, paragrafen)
      - Alinea-classificatie incl. pagina/heading-info (indien meta meegegeven)
      - Unified diff-preview (afgekort)
    """
    old_words = len(old_text.split())
    new_words = len(new_text.split())

    # Alinea’s + offsets
    old_paras, old_offsets = _split_paragraphs_with_offsets(old_text)
    new_paras, new_offsets = _split_paragraphs_with_offsets(new_text)

    # Pagina-offsets en heading-indexen (optioneel)
    old_pages = (old_meta or {}).get("page_offsets")
    new_pages = (new_meta or {}).get("page_offsets")
    old_head_idx = _headings_index(old_text)
    new_head_idx = _headings_index(new_text)

    classes = _classify_paragraphs(
        old_paras,
        new_paras,
        old_offsets,
        new_offsets,
        old_pages=old_pages,
        new_pages=new_pages,
        old_headings_idx=old_head_idx,
        new_headings_idx=new_head_idx,
        move_threshold=move_threshold,
        change_threshold=change_threshold,
    )

    # Diff-preview (afgekort)
    diff_iter = difflib.unified_diff(
        old_text.splitlines(), new_text.splitlines(),
        fromfile="Origineel", tofile="Nieuw", lineterm=""
    )
    diff_preview = "\n".join(list(diff_iter)[:2000])

    summary: Dict[str, Any] = {
        "old_words": old_words,
        "new_words": new_words,
        "delta_words": new_words - old_words,
        "old_chars": len(old_text),
        "new_chars": len(new_text),
        "delta_chars": len(new_text) - len(old_text),

        "paragraphs_old": len(old_paras),
        "paragraphs_new": len(new_paras),

        "counts": {
            "unchanged": len(classes["unchanged"]),
            "moved": len(classes["moved"]),
            "changed": len(classes["changed"]),
            "added": len(classes["added"]),
            "removed": len(classes["removed"]),
        },

        # Gelimiteerde voorbeelden
        "unchanged_examples": classes["unchanged"][:5],
        "moved_examples": classes["moved"][:10],
        "changed_examples": classes["changed"][:10],
        "added_examples": classes["added"][:10],
        "removed_examples": classes["removed"][:10],

        "thresholds": {"move": move_threshold, "change": change_threshold},
        "diff_preview": diff_preview,
    }
    return summary
