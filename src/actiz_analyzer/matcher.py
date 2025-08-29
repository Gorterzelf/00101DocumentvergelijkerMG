
"""
matcher.py — Multi-fase paragraafmatching op schaal.
Stappen:
  1) Exacte hash-match (snel)
  2) TF-IDF cosine top-k (lexicaal)
  3) (Optioneel) Azure embeddings cosine voor de beste kandidaten
"""
from __future__ import annotations
from typing import List, Dict, Any, Tuple, Optional
import hashlib
import re
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
try:
    from rapidfuzz.distance import JaroWinkler
except Exception:
    JaroWinkler = None

def _normalize(s: str) -> str:
    s = s.lower().strip()
    s = re.sub(r"\s+", " ", s)
    return s

def _hash_norm(s: str) -> str:
    return hashlib.sha1(_normalize(s).encode("utf-8", errors="ignore")).hexdigest()

def exact_hash_matches(A: List[str], B: List[str]) -> Tuple[Dict[int,int], set, set]:
    a_hashes = [_hash_norm(x) for x in A]
    b_hashes = [_hash_norm(x) for x in B]
    a_map = {}
    b_map = {}
    for i,h in enumerate(a_hashes):
        a_map.setdefault(h, []).append(i)
    for j,h in enumerate(b_hashes):
        b_map.setdefault(h, []).append(j)

    matches = {}
    matched_a = set()
    matched_b = set()
    for h, j_list in b_map.items():
        if h not in a_map: continue
        for j in j_list:
            cand = [i for i in a_map[h] if i not in matched_a]
            if not cand: continue
            i = min(cand, key=lambda x: abs(x - j))
            matches[i] = j
            matched_a.add(i)
            matched_b.add(j)
    return matches, matched_a, matched_b

def tfidf_topk(A: List[str], B: List[str], k: int = 5) -> Dict[int, List[Tuple[int,float]]]:
    vec = TfidfVectorizer(ngram_range=(1,2), min_df=1, max_df=0.9)
    X = vec.fit_transform(A + B)
    nA = len(A)
    XA = X[:nA]
    XB = X[nA:]
    sims = cosine_similarity(XA, XB)
    top = {}
    for i in range(nA):
        idx = np.argpartition(-sims[i], kth=min(k, sims.shape[1]-1))[:k]
        pairs = sorted([(int(j), float(sims[i,j])) for j in idx], key=lambda t: -t[1])
        top[i] = pairs
    return top

def best_alignment(A: List[str], B: List[str], k: int = 5, embed_fn=None, change_threshold=0.75, move_threshold=0.92):
    """
    Retourneert classificatie per paragraaf:
     - matches: list met dicts: {old_i, new_j, score, kind}
     - added: indices in B zonder match
     - removed: indices in A zonder match
    """
    matches, matched_a, matched_b = exact_hash_matches(A, B)

    results = []
    # Eerst exacte matches: label unchanged/moved
    for i, j in matches.items():
        kind = "unchanged" if i == j else "moved"
        results.append({"old_i": i, "new_j": j, "score": 1.0, "kind": kind})

    # Voor de rest: tf-idf + (optioneel) embeddings
    A_left = [i for i in range(len(A)) if i not in matched_a]
    B_left = [j for j in range(len(B)) if j not in matched_b]

    if A_left and B_left:
        # bouw lokale lijsten
        A_texts = [A[i] for i in A_left]
        B_texts = [B[j] for j in B_left]
        topk = tfidf_topk(A_texts, B_texts, k=k)
        # mapping van loc --> global index
        for ai_local, pairs in topk.items():
            i = A_left[ai_local]
            # beste kandidaat op tf-idf
            if not pairs: continue
            best_j_local, lex_score = pairs[0]
            j = B_left[best_j_local]
            score = lex_score

            # optioneel: embeddings verbeteren (alleen als embed_fn beschikbaar)
            if embed_fn is not None:
                vi = embed_fn(A[i])
                vj = embed_fn(B[j])
                if vi is not None and vj is not None:
                    # cosine
                    num = float(np.dot(vi, vj))
                    den = float(np.linalg.norm(vi) * np.linalg.norm(vj) + 1e-8)
                    emb = num / den if den > 0 else 0.0
                    # combineer (gewogen gemiddeld)
                    score = 0.35*lex_score + 0.65*emb

            # label
            kind = None
            if score >= move_threshold and i != j:
                kind = "moved"
            elif score >= change_threshold:
                kind = "changed"

            if kind:
                results.append({"old_i": i, "new_j": j, "score": float(score), "kind": kind})
                matched_a.add(i); matched_b.add(j)

    # Added / Removed
    added = [j for j in range(len(B)) if j not in matched_b]
    removed = [i for i in range(len(A)) if i not in matched_a]

    return {
        "pairs": sorted(results, key=lambda d: (d["kind"]!="moved", -d["score"])),
        "added": added,
        "removed": removed,
    }
