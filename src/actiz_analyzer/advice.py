"""
advice.py – terugkoppeladvies in ActiZ-stijl
Integreert:
- diff/paragraph-classificatie (moved/changed/added/removed)
- visiespiegeling (coverage + thema-afwijkingen + snippets)

Output: markdown string die direct in Streamlit kan worden gerenderd.
"""
from __future__ import annotations
from typing import Dict, Any, List


# ------------------------- helpers -------------------------

def _impact_level(diff_summary: Dict[str, Any], vision_findings: Dict[str, Any] | None) -> str:
    """
    Berekent een impactlabel o.b.v. omvang + aard (moved/changed/added/removed)
    en (optioneel) visie-coverage.
    """
    dw = abs(int(diff_summary.get("delta_words", 0)))
    counts = diff_summary.get("counts", {}) or {}
    moved = int(counts.get("moved", 0))
    changed = int(counts.get("changed", 0))
    added = int(counts.get("added", 0))
    removed = int(counts.get("removed", 0))

    # ruwe score
    score = 0
    score += dw / 1000.0            # 1000 woorden verschil ≈ +1 punt
    score += moved * 0.4            # verplaatsing weegt mee, maar lichter
    score += changed * 0.8          # inhoudelijk gewijzigd is zwaarder
    score += (added + removed) * 1  # toevoeging/verwijdering is het zwaarst

    # visie-coverage (lager = zwaarder)
    if vision_findings:
        cov = float(vision_findings.get("coverage_ratio", 0.0))
        if cov < 0.3:
            score += 2.0
        elif cov < 0.6:
            score += 1.0

    if score >= 8:
        return "zeer hoog"
    if score >= 4:
        return "hoog"
    if score >= 2:
        return "matig"
    return "laag"


def _top_moved_changed(diff_summary: Dict[str, Any], top_n: int = 5) -> List[str]:
    """Geef beknopte voorbeelden van moved/changed alinea's."""
    lines: List[str] = []

    for it in diff_summary.get("moved_examples", [])[:top_n]:
        lines.append(f"- 🔀 Verplaatst (old→new {it.get('old_index')}→{it.get('new_index')}): {it.get('excerpt','')[:160]}…")

    for it in diff_summary.get("changed_examples", [])[:top_n]:
        sim = it.get("similarity")
        lines.append(
            f"- ✏️ Gewijzigd (old→new {it.get('old_index')}→{it.get('new_index')}, sim={sim}): "
            f"{it.get('new_excerpt','')[:160]}…"
        )
    return lines


def _theme_deviations(vision_findings: Dict[str, Any], top_n: int = 6) -> List[str]:
    """
    Sorteer thema's op afwijking:
      -1 = ontbreekt in document (wel in visie)  → belangrijk
       1 = niet in visie (wel in document)       → check wenselijkheid
    Voeg korte snippet toe waar mogelijk (context).
    """
    themes = vision_findings.get("themes", []) if vision_findings else []
    # sorteer: afwijking eerst, dan op hits
    def keyf(t):
        return (abs(t.get("afwijking", 0)), t.get("doc_hits", 0) + t.get("visie_hits", 0))
    ranked = sorted(themes, key=keyf, reverse=True)[:top_n]

    out: List[str] = []
    for t in ranked:
        aw = int(t.get("afwijking", 0))
        label = t.get("thema", "Onbekend thema")
        doc_hits = t.get("doc_hits", 0)
        vis_hits = t.get("visie_hits", 0)

        # kies snippet (doc als beschikbaar, anders visie)
        snip = ""
        if t.get("doc_snippets"):
            snip = t["doc_snippets"][0][:180].replace("\n", " ")
        elif t.get("visie_snippets"):
            snip = t["visie_snippets"][0][:180].replace("\n", " ")

        if aw == -1:
            note = "⛔ Thema komt wel in de ActiZ-visie voor, maar ontbreekt in het document."
        elif aw == 1:
            note = "ℹ️ Thema is prominent in het document maar niet in de ActiZ-visie — check positie."
        else:
            note = "✅ Thema lijkt in lijn of is ambigue."

        line = f"- **{label}** (doc/visie hits: {doc_hits}/{vis_hits}) — {note}"
        if snip:
            line += f"\n  > _{snip}_"
        out.append(line)
    return out


# ------------------------- main -------------------------

def generate_advice(diff_summary: Dict[str, Any], vision_findings: Dict[str, Any] | None) -> str:
    """
    Genereert een compacte adviessectie in ActiZ-toon.
    Integreert:
      - impactlabel op basis van omvang + soort wijzigingen
      - top moved/changed voorbeelden (kort)
      - top thema-afwijkingen uit visiespiegeling
      - handelingsperspectief
    """
    impact = _impact_level(diff_summary, vision_findings)

    counts = diff_summary.get("counts", {}) or {}
    moved = int(counts.get("moved", 0))
    changed = int(counts.get("changed", 0))
    added = int(counts.get("added", 0))
    removed = int(counts.get("removed", 0))

    lines: List[str] = []
    lines.append("## Terugkoppeladvies (concept, ActiZ-stijl)")
    lines.append(f"- **Inschatting impact:** {impact}")
    lines.append(
        f"- **Wijzigingsprofiel:** +{added} toegevoegd, −{removed} verwijderd, ✏️ {changed} gewijzigd, 🔀 {moved} verplaatst"
    )

    # moved/changed voorbeelden
    mc = _top_moved_changed(diff_summary, top_n=5)
    if mc:
        lines.append("\n### Belangrijke tekstwijzigingen (selectie)")
        lines.extend(mc)

    # visiespiegeling
    if vision_findings:
        cov = vision_findings.get("coverage_ratio", 0.0)
        lines.append(f"\n### Spiegeling aan ActiZ-visie (coverage: {cov:.0%})")
        dev = _theme_deviations(vision_findings, top_n=6)
        if dev:
            lines.extend(dev)
        else:
            lines.append("- Geen duidelijke thema-afwijkingen gevonden op deze baseline.")

    # handelingsperspectief
    lines.append("\n### Aanpak / vervolgstappen")
    lines.append("- **Check inhoudelijk**: beoordeel de ✏️ *gewijzigde* en 🔀 *verplaatste* passages op beleidsinhoud, context en consequenties.")
    lines.append("- **Borg consistentie**: stem *toegevoegd* en *verwijderd* af met de meest recente afspraken/kaders.")
    lines.append("- **Visie-alignment**: waar ⛔ ontbreekt t.o.v. visie, plan gericht overleg met betrokken beleidsteams.")
    lines.append("- **Bewijsvoering** (in volgende versie): voeg citaten en paginanummers toe via RAG-modus.")
    lines.append("- **Communicatie**: bereid kernboodschap voor richting stakeholders op basis van bovenstaande punten.")

    return "\n".join(lines)
