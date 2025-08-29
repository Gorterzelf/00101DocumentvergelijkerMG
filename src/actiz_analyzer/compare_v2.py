
"""
compare_v2.py — Nieuwe vergelijkingspijplijn met extract + matcher.
Compatibel met huidige datastructuren waar mogelijk.
"""
from __future__ import annotations
from typing import Dict, Any, List, Optional
from . import extract as EX  # if used as package; else adjust import
from . import matcher as M
import re

def _split_paragraphs(text: str) -> List[str]:
    return [p.strip() for p in re.split(r"\n{2,}", text or "") if p.strip()]

def compare_documents_v2(old_bytes: bytes, new_bytes: bytes) -> Dict[str, Any]:
    old_ex = EX.extract_from_pdf_bytes(old_bytes)
    new_ex = EX.extract_from_pdf_bytes(new_bytes)

    A = [blk["text"] for blk in old_ex["blocks"]]
    B = [blk["text"] for blk in new_ex["blocks"]]

    align = M.best_alignment(A, B, k=5, embed_fn=None)  # plug Azure embeddings later

    # bouw summary in lijn met differ.py zoveel mogelijk
    counts = {"unchanged":0,"moved":0,"changed":0,"added":len(align["added"]),"removed":len(align["removed"])}
    moved_examples = []
    changed_examples = []
    unchanged_examples = []

    for p in align["pairs"]:
        kind = p["kind"]
        i, j, sc = p["old_i"], p["new_j"], p["score"]
        if kind == "moved":
            counts["moved"] += 1
            moved_examples.append({
                "old_index": i, "new_index": j,
                "excerpt": B[j][:240].replace("\n"," "),
                "similarity": round(sc,3),
                "old_page": old_ex["blocks"][i]["page"] if i < len(old_ex["blocks"]) else None,
                "new_page": new_ex["blocks"][j]["page"] if j < len(new_ex["blocks"]) else None,
                "old_heading": old_ex["blocks"][i].get("heading_path"),
                "new_heading": new_ex["blocks"][j].get("heading_path"),
                "distance": abs(i-j)
            })
        elif kind == "changed":
            counts["changed"] += 1
            changed_examples.append({
                "old_index": i, "new_index": j,
                "similarity": round(sc,3),
                "old_excerpt": A[i][:180].replace("\n"," "),
                "new_excerpt": B[j][:180].replace("\n"," "),
                "old_page": old_ex["blocks"][i]["page"] if i < len(old_ex["blocks"]) else None,
                "new_page": new_ex["blocks"][j]["page"] if j < len(new_ex["blocks"]) else None,
                "old_heading": old_ex["blocks"][i].get("heading_path"),
                "new_heading": new_ex["blocks"][j].get("heading_path"),
            })
        elif kind == "unchanged":
            counts["unchanged"] += 1
            unchanged_examples.append({
                "old_index": i, "new_index": j,
                "excerpt": B[j][:240].replace("\n"," "),
            })

    added_examples = []
    for j in align["added"]:
        added_examples.append({
            "new_index": j,
            "excerpt": B[j][:180].replace("\n"," "),
            "new_page": new_ex["blocks"][j]["page"] if j < len(new_ex["blocks"]) else None,
            "new_heading": new_ex["blocks"][j].get("heading_path"),
        })
    removed_examples = []
    for i in align["removed"]:
        removed_examples.append({
            "old_index": i,
            "excerpt": A[i][:180].replace("\n"," "),
            "old_page": old_ex["blocks"][i]["page"] if i < len(old_ex["blocks"]) else None,
            "old_heading": old_ex["blocks"][i].get("heading_path"),
        })

    delta_words = sum(len(b.split()) for b in B) - sum(len(a.split()) for a in A)

    return {
        "old_words": sum(len(a.split()) for a in A),
        "new_words": sum(len(b.split()) for b in B),
        "delta_words": delta_words,
        "paragraphs_old": len(A),
        "paragraphs_new": len(B),
        "counts": counts,
        "unchanged_examples": unchanged_examples[:5],
        "moved_examples": moved_examples[:10],
        "changed_examples": changed_examples[:10],
        "added_examples": added_examples[:10],
        "removed_examples": removed_examples[:10],
        "thresholds": {"move": 0.92, "change": 0.75},
        "meta": {
            "old_source": old_ex["meta"]["source"],
            "new_source": new_ex["meta"]["source"],
            "old_low_text": old_ex["meta"].get("low_text"),
            "new_low_text": new_ex["meta"].get("low_text"),
        }
    }
