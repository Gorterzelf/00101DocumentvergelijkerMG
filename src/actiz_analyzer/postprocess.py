"""
postprocess.py – vertaalt ruwe diff/visie-resultaten naar een overzichtstabel met:
- Paragraaf/Thema
- Locatie (A → B)        ← NIEUW (hoofdstuk/paragraaf + paginanummer)
- Versie A vs. Versie B (citaat)
- Verschil/Impact
- Afwijking t.o.v. ActiZ-visie
- Concept Terugkoppeladvies
- Kerngroep/Commissie

Werkt samen met differ.py (dat pagina- en heading-informatie toevoegt).
"""

from __future__ import annotations
from typing import Dict, Any, List
import re
import difflib
# === Centrale samenvatter voor oud/nieuw ===
from .llm import summarize_change

# === Mapping ActiZ-groepen → trefwoorden (kan later naar config) ===
GROUP_KEYWORDS = {
    "Kerngroep Zorg Thuis": [
        # wijkverpleging / thuiszorg / Wlz-zorg thuis
        "wijkverpleging", "wijkverpleeg", "wijkverpleegkundige", "wijkzuster",
        "thuiszorg", "zorg thuis", "wlz-zorg thuis", "zorg zonder verblijf",
        "geclusterd wonen", "ongeclusterd", "vpt", "mpt", "pgb", "meerzorg",
        "extra kosten thuis", "ekt",
        # passend/opschalen/afschalen & sociale context
        "passende zorg", "opschalen", "afschalen", "sociale context",
        "mantelzorg(druk|er)?", "overbelasting mantelzorg", "respijt", "logeerzorg",
        # reablement & eigen regie
        "reablement", "eigen regie", "zelfredzaamheid", "kwaliteit van bestaan",
        # domeinoverstijgend samenspel Zvw/Wmo/Wlz
        "zvw", "wmo", "wlz", "domeinoverstijgend", "wijkverpleegkundige indicatie"
    ],

    "Kerngroep Revalidatie & Herstel": [
        # GRZ / ELV / herstel
        "geriatrische revalidatie", "grz", "herstelzorg", "revalidatie",
        "eerstelijns verblijf", "elv", "extramurale behandeling",
        # overdrachten / keten
        "transitie van zorg", "medisch generalistische zorg", "mgz",
        "verplaatste zorg", "ontslag naar huis", "nazorg", "valpreventie",
        # doelgroepen die vaak onder GRZ/ELV vallen
        "na ziekenhuisopname", "functieherstel", "mobiliteitstraining"
    ],

    "Kerngroep Wonen & Zorg": [
        # verblijf / opnametoets / verpleeghuis
        "verpleeghuis", "verblijf", "toegang verblijf", "opnametoets",
        "afwegingskader", "behandeling in verpleeghuis",
        "met behandeling", "zonder behandeling",
        # wonen & bouwen (geclusterd/geschikt wonen)
        "geclusterd wonen", "woonzorg", "geschikte woonomgeving",
        "scheiden wonen en zorg", "beschermd wonen",
        # herindicaties verpleeghuis
        "herindicatie", "herindicaties", "zorgprofielwijziging"
    ],

    "Commissie Arbeid": [
        # arbeidsmarkt & behoud
        "arbeidsmarkt", "personeelstekort", "instroom", "behoud", "opleiden",
        "vig", "werkdruk", "roostering", "scholing", "praktijkleren",
        # arbeidsvoorwaarden
        "cao", "cao vvt", "loon", "reiskosten", "onregelmatigheidstoeslag",
        "verlof", "verzuim", "duurzame inzetbaarheid",
        # mantelzorg & werkbalans (SER-lijn)
        "werk en mantelzorg", "mantelzorgvriendelijke werkgever", "combinatie werk en zorg"
    ],

    "Commissie Digitaal Denken en Doen": [
        # digitale/hybride zorg & tech
        "digitale zorg", "hybride zorg", "beeldzorg", "domotica",
        "medicijndispenser", "ehealth", "zorgtechnologie",
        # data/uitwisseling/standaarden
        "iWlz", "wegiz", "eOverdracht", "nvs", "ldn", "kik-v",
        "databeschikbaarheid", "gegevensuitwisseling", "ecd", "epd",
        # AI-traject
        "kunstmatige intelligentie", "ai", "generatieve ai", "digitale collega",
        # privacy/veiligheid
        "avg", "ict-veiligheid", "informatiebeveiliging", "cybersecurity",
        # financiering/opschaling
        "sto(z)?", "opschaling technologie", "bekostiging technologie", "silikom|silikom?"  # laat staan of verwijder als niet gebruikt
    ],

    "ActiZ Jeugd": [
        # bekende ActiZ-Jeugd-lijn
        "één gezin, één plan, één regisseur",
        "jeugdwet", "jeugdhulp", "jeugd-ggz",
        "wijkteam jeugd", "veilig thuis", "jeugd en gezin"
    ],
}


GROUP_PATTERNS: Dict[str, re.Pattern] = {
    group: re.compile(r"\b(" + "|".join([re.escape(k) for k in kws]) + r")\b", re.IGNORECASE)
    for group, kws in GROUP_KEYWORDS.items()
}


# === Helpers: tekst ===
def _diff_html_for(kind: str, old_text: str, new_text: str) -> str:
    """
    Maak één visueel citaat voor in lijst/kaart-weergave.
    - changed: inline woorden-diff (del/ins)
    - added  : alleen <ins>nieuw</ins>
    - removed: alleen <del>oud</del>
    - moved  : toon tekst neutraal met 'verplaatst' label
    """
    kind = (kind or "").lower()
    old_text = (old_text or "").strip()
    new_text = (new_text or "").strip()

    if kind == "changed":
        return _inline_diff(old_text, new_text)

    if kind == "added":
        return f"… <ins style='color:green;'>{_short(new_text, 300)}</ins> …"

    if kind == "removed":
        return f"… <del style='color:red;'>{_short(old_text, 300)}</del> …"

    if kind == "moved":
        # dezelfde inhoud, andere plek
        return f"… { _short(new_text or old_text, 300) } … <span style='background:#eef;padding:2px 6px;border-radius:6px;'>verplaatst</span>"

    # fallback
    return f"… { _short(new_text or old_text, 300) } …"


def _short(s: str, n: int = 240) -> str:
    s = (s or "").replace("\n", " ")
    return s[:n] + ("…" if len(s) > n else "")

def _context_snippet(text: str, center: str, window_words: int = 10) -> str:
    """Eenvoudige context: ~10 woorden voor/na het begin van 'center'."""
    if not text or not center:
        return (text or "")[:240]
    words = text.split()
    center_words = center.split()
    try:
        anchor = center_words[0]
        idx = next(i for i,w in enumerate(words) if w.lower().startswith(anchor.lower()))
    except StopIteration:
        return (text or "")[:240]
    a = max(0, idx - window_words)
    b = min(len(words), idx + len(center_words) + window_words)
    return " ".join(words[a:b])

def _inline_diff(old: str, new: str) -> str:
    """HTML met rood <del> en groen <ins> (woordniveau)."""
    a, b = old.split(), new.split()
    out = []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b).get_opcodes():
        if op == "equal":
            out.append(" " + " ".join(a[i1:i2]))
        elif op == "delete":
            out.append(" <del style='color:red;'>" + " ".join(a[i1:i2]) + "</del>")
        elif op == "insert":
            out.append(" <ins style='color:green;'>" + " ".join(b[j1:j2]) + "</ins>")
        elif op == "replace":
            out.append(" <del style='color:red;'>" + " ".join(a[i1:i2]) + "</del>")
            out.append(" <ins style='color:green;'>" + " ".join(b[j1:j2]) + "</ins>")
    return "…" + "".join(out) + "…"


# === Helpers: impact, visie, groepen ===
def _impact_label(kind: str, similarity: float | None = None) -> str:
    k = (kind or "").lower()
    if k == "added":
        return "TOEGEVOEGD"
    if k == "removed":
        return "VERWIJDERD"
    if k == "moved":
        return "VERPLAATST"
    if k == "changed":
        if similarity is None:
            return "AANGEPAST"
        if similarity >= 0.90:
            return "AANGEPAST (klein)"
        if similarity >= 0.75:
            return "AANGEPAST (inhoudelijk)"
        return "AANGEPAST (groot)"
    return "ONBEKEND"

def _vision_note(themes: List[Dict[str, Any]]) -> str:
    if not themes:
        return ""
    ranked = sorted(
        themes,
        key=lambda x: (abs(x.get("afwijking", 0)), x.get("doc_hits", 0) + x.get("visie_hits", 0)),
        reverse=True,
    )
    t = ranked[0]
    aw = t.get("afwijking", 0)
    label = t.get("thema", "Thema")
    if aw == -1:
        return f"⛔ {label} ontbreekt in document (wel in visie)."
    if aw == 1:
        return f"ℹ️ {label} is prominent in document maar niet in visie."
    return f"✅ {label} lijkt in lijn/ambigue."

def _assign_groups(text: str) -> str:
    if not text:
        return "—"
    hits: List[str] = []
    for group, pat in GROUP_PATTERNS.items():
        if pat.search(text):
            hits.append(group)
    if not hits:
        return "—"
    order = [
        "Kerngroep Zorg Thuis",
        "Kerngroep Revalidatie & Herstel",
        "Kerngroep Wonen & Zorg",
        "Commissie Arbeid",
        "Commissie Digitaal Denken en Doen",
        "ActiZ Jeugd",
    ]
    hits_sorted = [g for g in order if g in hits] + [g for g in hits if g not in order]
    return ", ".join(dict.fromkeys(hits_sorted))  # dedupe, volgorde stabiel


# === Helpers: locatie-formatting (hoofdstuk + pagina) ===
def _fmt_loc_single(heading: str | None, page: int | None, side: str) -> str:
    """Format één kant (A of B)."""
    parts: List[str] = []
    if heading:
        parts.append(heading)
    if page:
        parts.append(f"p. {page}")
    if not parts:
        return "—"
    return " / ".join(parts)

def _fmt_loc_change(it: Dict[str, Any]) -> str:
    """
    Locatieveld voor verschillende types:
      - moved/changed: A → B
      - added       : — → B
      - removed     : A → —
    """
    kind = it.get("__kind__", "")
    if kind in ("moved", "changed"):
        a = _fmt_loc_single(it.get("old_heading"), it.get("old_page"), "A")
        b = _fmt_loc_single(it.get("new_heading"), it.get("new_page"), "B")
        return f"{a} → {b}"
    if kind == "added":
        b = _fmt_loc_single(it.get("new_heading"), it.get("new_page"), "B")
        return f"— → {b}"
    if kind == "removed":
        a = _fmt_loc_single(it.get("old_heading"), it.get("old_page"), "A")
        return f"{a} → —"
    return "—"


# === Overzichtsbouwers ===
def build_overview_rows(
    diff_summary: Dict[str, Any],
    vision_findings: Dict[str, Any] | None,
    max_rows: int = 20,
) -> List[Dict[str, str]]:
    """
    Maakt tabelrijen op basis van diff-resultaten en (optioneel) visie.
    Verrijkt met 'Kerngroep/Commissie' en 'Locatie (A → B)'.
    """
    rows: List[Dict[str, str]] = []

    # 1) CHANGED
    for it in diff_summary.get("changed_examples", [])[: max_rows // 2]:
        it = dict(it); it["__kind__"] = "changed"

        thema = f"Paragraaf {it.get('new_index','?')}"
        old_snip = _context_snippet(it.get("old_excerpt",""), it.get("old_excerpt",""))
        new_snip = _context_snippet(it.get("new_excerpt",""), it.get("new_excerpt",""))
        citaat = f"A: \"{_short(old_snip, 280)}\"<br>B: \"{_short(new_snip, 280)}\""
        impact = _impact_label("changed", it.get("similarity"))
        afwijk = _vision_note(vision_findings.get("themes", []) if vision_findings else [])
        advies = "Verifieer inhoudelijke wijziging met eigenaar dossier; check effect op afspraken/kaders."
        groepen = _assign_groups(" ".join([old_snip, new_snip]))
        loc = _fmt_loc_change(it)
        vis = _diff_html_for("changed", old_snip, new_snip)

        rows.append({
            "Paragraaf/Thema": thema,
            "Locatie (A → B)": loc,
            "Versie A vs. Versie B (citaat)": citaat,
            "Verschil/Impact": impact,
            "Afwijking t.o.v. ActiZ-visie": afwijk,
            "Concept Terugkoppeladvies": advies,
            "Kerngroep/Commissie": groepen,
            "_old_plain": old_snip,                  # ← ALTIJD aanwezig
            "_new_plain": new_snip,                  # ← ALTIJD aanwezig
            "diff_html": vis,                        # ← NIEUW: visueel citaat
            "_kind": "changed",                      # handig voor UI
        })


    # 2) MOVED
    for it in diff_summary.get("moved_examples", [])[: max_rows // 3]:
        it = dict(it); it["__kind__"] = "moved"

        thema = f"Paragraaf {it.get('new_index','?')}"
        snip = _short(it.get("excerpt", ""), 280)
        citaat = f"\"{snip}\""
        impact = _impact_label("moved", it.get("similarity"))
        afwijk = _vision_note(vision_findings.get("themes", []) if vision_findings else [])
        advies = "Duid in communicatie waarom deze passage prominenter/minder prominent is geplaatst."
        groepen = _assign_groups(snip)
        loc = _fmt_loc_change(it)
        vis = _diff_html_for("moved", snip, snip)

        rows.append({
            "Paragraaf/Thema": thema,
            "Locatie (A → B)": loc,
            "Versie A vs. Versie B (citaat)": citaat,
            "Verschil/Impact": impact,
            "Afwijking t.o.v. ActiZ-visie": afwijk,
            "Concept Terugkoppeladvies": advies,
            "Kerngroep/Commissie": groepen,
            "_old_plain": snip,                      # ← aanwezig (zelfde inhoud)
            "_new_plain": snip,                      # ← aanwezig
            "diff_html": vis,
            "_kind": "moved",
        })


    # 3) ADDED
    for it in diff_summary.get("added_examples", [])[: max_rows // 6]:
        it = dict(it); it["__kind__"] = "added"

        thema = f"Paragraaf {it.get('new_index','?')}"
        snip = _short(it.get("excerpt", ""), 280)
        citaat = f"B: \"{snip}\""
        impact = _impact_label("added")
        afwijk = _vision_note(vision_findings.get("themes", []) if vision_findings else [])
        advies = "Beoordeel of dit aansluit op ActiZ-prioriteiten; benut dit als haakje richting stakeholders."
        groepen = _assign_groups(snip)
        loc = _fmt_loc_change(it)
        vis = _diff_html_for("added", "", snip)

        rows.append({
            "Paragraaf/Thema": thema,
            "Locatie (A → B)": loc,
            "Versie A vs. Versie B (citaat)": citaat,
            "Verschil/Impact": impact,
            "Afwijking t.o.v. ActiZ-visie": afwijk,
            "Concept Terugkoppeladvies": advies,
            "Kerngroep/Commissie": groepen,
            "_old_plain": "",                        # ← leeg maar aanwezig
            "_new_plain": snip,
            "diff_html": vis,
            "_kind": "added",
        })


    # 4) REMOVED
    for it in diff_summary.get("removed_examples", [])[: max_rows // 6]:
        it = dict(it); it["__kind__"] = "removed"

        thema = f"Paragraaf {it.get('old_index','?')}"
        snip = _short(it.get("excerpt", ""), 280)
        citaat = f"A: \"{snip}\""
        impact = _impact_label("removed")
        afwijk = _vision_note(vision_findings.get("themes", []) if vision_findings else [])
        advies = "Vraag toelichting op het schrappen; beschrijf risico’s en mogelijke alternatieven voor borging."
        groepen = _assign_groups(snip)
        loc = _fmt_loc_change(it)
        vis = _diff_html_for("removed", snip, "")

        rows.append({
            "Paragraaf/Thema": thema,
            "Locatie (A → B)": loc,
            "Versie A vs. Versie B (citaat)": citaat,
            "Verschil/Impact": impact,
            "Afwijking t.o.v. ActiZ-visie": afwijk,
            "Concept Terugkoppeladvies": advies,
            "Kerngroep/Commissie": groepen,
            "_old_plain": snip,
            "_new_plain": "",                        # ← leeg maar aanwezig
            "diff_html": vis,
            "_kind": "removed",
        })

    return rows


def build_summary_lines(diff_summary: Dict[str, Any], vision_findings: Dict[str, Any] | None) -> List[str]:
    c = diff_summary.get("counts", {}) or {}
    cov = vision_findings.get("coverage_ratio", None) if vision_findings else None
    parts = [
        f"Δ woorden: {diff_summary.get('delta_words', 0)}",
        f"Toegevoegd: {c.get('added', 0)} • Verwijderd: {c.get('removed', 0)} • Gewijzigd: {c.get('changed', 0)} • Verplaatst: {c.get('moved', 0)}",
    ]
    if cov is not None:
        parts.append(f"Visie-coverage: {cov:.0%}")
    return parts
# === VOLLEDIGE TABEL VOLGENS MARTIJN ===

from .llm import summarize_change  # gebruikt Azure OpenAI als sleutels staan

def _fmt_para(side: str, heading: str | None, page: int | None, idx: int | None) -> str:
    """
    Bouw een compacte paragraafstring voor 'paragraaf oud/nieuw'.
    - voorkeur: heading + p.<nr>
    - fallback: Paragraaf <index>
    """
    parts = []
    if heading:
        parts.append(str(heading))
    if page:
        parts.append(f"p. {page}")
    if parts:
        return " / ".join(parts)
    return f"Paragraaf {idx if idx is not None else '—'}"

def _type_nl(kind: str) -> str:
    """
    Jouw gewenste type-waarden: 'gewijzigd', 'verplaatst', 'nieuw'.
    We nemen alleen changed/moved/added op; 'removed' slaan we over.
    """
    k = (kind or "").lower()
    if k == "changed":
        return "gewijzigd"
    if k == "moved":
        return "verplaatst"
    if k == "added":
        return "nieuw"
    return "—"
    
# === Centrale samenvatter voor oud/nieuw (AI + fallback) ===
def summarize_pair(
    kind: str,
    old_snip: str,
    new_snip: str,
    heading: str | None = None,
    page: int | str | None = None,
    use_ai: bool = True,
) -> tuple[str, str]:
    """Retourneert (sum_old, sum_new). Probeert AI; valt terug op rule-based tekst."""
    def first_sentence(txt: str, max_len: int = 180) -> str:
        t = (txt or "").replace("\n", " ").strip()
        if not t:
            return ""
        cut = min(len(t), max_len)
        dot = t.find(". ")
        if 0 < dot < cut:
            cut = dot + 1
        return t[:cut].strip()

    def rule_summary(k: str, o: str, n: str) -> tuple[str, str]:
        k = (k or "").lower()
        if k == "moved":
            s = "Passage verplaatst; inhoud lijkt gelijk."
            return (s, s)
        if k == "added":
            return ("", f"Nieuwe passage: {first_sentence(n)}")
        if k == "removed":
            return (f"Passage verwijderd: {first_sentence(o)}", "")
        # changed
        return (first_sentence(o), first_sentence(n))

    if not use_ai:
        return rule_summary(kind, old_snip, new_snip)

    try:
        s_old = summarize_change(old_snip, old_snip, heading_path=heading or "", page=str(page or "")) or ""
        s_new = summarize_change(old_snip, new_snip, heading_path=heading or "", page=str(page or "")) or ""
        if not (s_old.strip() or s_new.strip()):
            return rule_summary(kind, old_snip, new_snip)
        return s_old.strip(), s_new.strip()
    except Exception:
        return rule_summary(kind, old_snip, new_snip)


def build_full_table(
    diff_summary: Dict[str, Any],
    vision_findings: Dict[str, Any] | None = None,
    *,
    include_removed: bool = False,
    use_ai_summaries: bool = True,
) -> List[Dict[str, Any]]:
    """
    Combinerende tabel met kolommen:
    nummer | kerngroepen/commissies | type | paragraaf oud | tekst oud | ai samenvatting oud |
    paragraaf nieuw | tekst nieuw | ai samenvatting nieuw | visie over dit standpunt | terugkoppeladvies

    - Alleen 'changed'/'moved'/'added' (jouw set). 'removed' optioneel via include_removed.
    - AI-samenvattingen via Azure OpenAI als keys aanwezig; anders lege string.
    """
    rows: List[Dict[str, Any]] = []
    n = 0

    def _vision_cell() -> str:
        # Eén compacte noot zoals in postprocess _vision_note
        return _vision_note(vision_findings.get("themes", []) if vision_findings else [])

    def _advies_for(kind: str) -> str:
        k = (kind or "").lower()
        if k == "changed":
            return "Verifieer de inhoudelijke wijziging met dossier-eigenaar; check effect op afspraken/kaders."
        if k == "moved":
            return "Leg in communicatie uit waarom de passage prominenter/minder prominent is geplaatst."
        if k == "added":
            return "Beoordeel of dit aansluit op ActiZ-prioriteiten en benut dit als haakje richting stakeholders."
        if k == "removed":
            return "Vraag toelichting op schrappen; beschrijf risico’s en alternatieven voor borging."
        return ""

    def _ai_sum(old_snip: str, new_snip: str, heading: str | None, page: int | None) -> tuple[str, str]:
        if not use_ai_summaries:
            return "", ""
        try:
            # Korte samenvatting per kant. Voor 'added' is oud leeg; voor 'removed' is nieuw leeg.
            s_old = summarize_change(old_snip, old_snip, heading_path=heading or "", page=str(page or "")) or ""
            s_new = summarize_change(old_snip, new_snip, heading_path=heading or "", page=str(page or "")) or ""
            return s_old.strip(), s_new.strip()
        except Exception:
            return "", ""

    # Helpers om één rij te maken
    def _push(kind: str, old_idx=None, new_idx=None, old_excerpt="", new_excerpt="",
              old_heading=None, new_heading=None, old_page=None, new_page=None):
        nonlocal n
        if kind == "removed" and not include_removed:
            return
        # Alleen gewenste types
        if kind not in ("changed", "moved", "added") and not include_removed:
            return

        n += 1
        # Para-labels
        para_old = _fmt_para("A", old_heading, old_page, old_idx)
        para_new = _fmt_para("B", new_heading, new_page, new_idx)

        # Groepen op basis van inhoud
        kern = _assign_groups(" ".join(filter(None, [old_excerpt, new_excerpt])))

        # AI-samenvattingen (kort)
        s_old, s_new = summarize_pair(
            kind,
            old_excerpt,
            new_excerpt,
            new_heading or old_heading,
            new_page or old_page,
            use_ai=use_ai_summaries,   # ← deze parameter heb je al in build_full_table
)


        rows.append({
            "nummer": n,
            "kerngroepen/commissies": kern,
            "type": _type_nl(kind),
            "paragraaf oud": para_old if kind != "added" else "—",
            "tekst oud": (old_excerpt or "").strip(),
            "ai samenvatting oud": s_old,
            "paragraaf nieuw": para_new if kind != "removed" else "—",
            "tekst nieuw": (new_excerpt or "").strip(),
            "ai samenvatting nieuw": s_new,
            "visie over dit standpunt": _vision_cell(),
            "terugkoppeladvies": _advies_for(kind),
        })

    # CHANGED
    for it in diff_summary.get("changed_examples", []):
        _push(
            "changed",
            old_idx=it.get("old_index"),
            new_idx=it.get("new_index"),
            old_excerpt=it.get("old_excerpt", ""),
            new_excerpt=it.get("new_excerpt", ""),
            old_heading=it.get("old_heading"),
            new_heading=it.get("new_heading"),
            old_page=it.get("old_page"),
            new_page=it.get("new_page"),
        )

    # MOVED
    for it in diff_summary.get("moved_examples", []):
        # moved heeft 1 excerpt; gebruik die voor beide kanten
        ex = it.get("excerpt", "")
        _push(
            "moved",
            old_idx=it.get("old_index"),
            new_idx=it.get("new_index"),
            old_excerpt=ex,
            new_excerpt=ex,
            old_heading=it.get("old_heading"),
            new_heading=it.get("new_heading"),
            old_page=it.get("old_page"),
            new_page=it.get("new_page"),
        )

    # ADDED
    for it in diff_summary.get("added_examples", []):
        _push(
            "added",
            old_idx=None,
            new_idx=it.get("new_index"),
            old_excerpt="",
            new_excerpt=it.get("excerpt", ""),
            old_heading=None,
            new_heading=it.get("new_heading"),
            old_page=None,
            new_page=it.get("new_page"),
        )

    # REMOVED (alleen als je ze mee wilt nemen)
    if include_removed:
        for it in diff_summary.get("removed_examples", []):
            _push(
                "removed",
                old_idx=it.get("old_index"),
                new_idx=None,
                old_excerpt=it.get("excerpt", ""),
                new_excerpt="",
                old_heading=it.get("old_heading"),
                new_heading=None,
                old_page=it.get("old_page"),
                new_page=None,
            )

    return rows
