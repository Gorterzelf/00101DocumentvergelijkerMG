import sys
from pathlib import Path
from typing import Optional, Dict, Any, List
import os
import time
import traceback
from datetime import datetime


import pandas as pd
import streamlit as st
from contextlib import contextmanager

# ---- DOCX export ----
from docx import Document
from docx.shared import Pt, Inches, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.oxml import OxmlElement

# ---- PDF export ----
from reportlab.lib.pagesizes import A4
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, Image
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.lib import colors

import html

@contextmanager
def _timer(registry: dict, key: str):
    t0 = time.perf_counter()
    try:
        yield
    finally:
        registry[key] = round((time.perf_counter() - t0) * 1000)  # ms


# ---------- Projectpad toevoegen ----------
ROOT = Path(__file__).resolve().parent
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))
from actiz_analyzer.config import get_config
cfg = get_config()  # ← nodig als OCR wordt gebruikt




# ---------- Projectmodules ----------
try:
    from actiz_analyzer import llm
    from actiz_analyzer.loaders import load_document
    from actiz_analyzer.differ import compare_texts
    from actiz_analyzer.vision_compare import compare_with_vision
    from actiz_analyzer.advice import generate_advice
    from actiz_analyzer.postprocess import (
        build_overview_rows,
        build_summary_lines,
        _inline_diff,
        _diff_html_for,
        build_full_table,
        summarize_pair,
    )
    # OCR-module optioneel
    try:
        from actiz_analyzer.azure_di import extract_via_azure_di
    except Exception:
        extract_via_azure_di = None
except Exception as e:
    st.set_page_config(page_title="ActiZ Document Analyzer", layout="wide")
    st.error(f"Core-modules niet geladen: {e}")
    st.stop()


# ---------- UI header ----------
st.set_page_config(page_title="ActiZ Document Analyzer", layout="wide")
st.markdown(
    """
    <style>
       body, div, p, span, h1, h2, h3, h4 { font-family: Verdana, Arial, sans-serif; }
       .actiz-card {
          padding: 12px; border: 1px solid #e6e6e6; border-radius: 8px;
          background: #FAFBFD; margin-bottom: 10px; box-shadow: 0 1px 2px rgba(0,0,0,.05);
      }
      .actiz-header { font-weight: 600; color: #005F9E; }
      .actiz-sub { font-size: 12px; color: #555; }
      .actiz-group { font-size: 12px; color: #2b6e22; margin-top: 4px; }
      .tag { display:inline-block; padding:2px 10px; border-radius:999px; font-size:12px; line-height:18px; }
      /* Badge-kleuren per afdeling (ActiZ-huisstijl) */
      .tag.default { border:1px solid #A5A4A3; color:#545352; background: rgba(165,164,163,0.10); }
      .tag.zorg-thuis      { border:1px solid #14AB78; color:#14AB78; background: rgba(20,171,120,0.08); }
      .tag.revalidatie     { border:1px solid #00A1B4; color:#00A1B4; background: rgba(0,161,180,0.08); }
      .tag.wonen-zorg      { border:1px solid #3D0A85; color:#3D0A85; background: rgba(61,10,133,0.08); }
      .tag.arbeid          { border:1px solid #A91352; color:#A91352; background: rgba(169,19,82,0.08); }
      .tag.digitaal        { border:1px solid #F9B000; color:#B87C00; background: rgba(249,176,0,0.12); }
      .tag.jeugd           { border:1px solid #7B7A78; color:#545352; background: rgba(123,122,120,0.10); }
    </style>

    <div style="display:flex;align-items:center;gap:16px;margin-bottom:12px;">
      <img src="assets/actiz_logo.png" alt="ActiZ" height="40">
      <h2 style="margin:0;color:#005F9E;">ActiZ Document Analyzer</h2>
    </div>
    <hr style="border:1px solid #4E9E36;"/>
    """,
    unsafe_allow_html=True,
)

# ---------- Sidebar ----------
with st.sidebar:
    st.subheader("Handleiding")
    st.markdown(
        """
- **Stap 1.** Upload *Origineel* en *Nieuw* (PDF/DOCX/TXT).  
- **Stap 2.** (Optioneel) Upload de **ActiZ-visie**.  
- **Stap 3.** Klik **Analyse uitvoeren**.  
        """
    )
    st.caption("Huisstijl: blauw `#005F9E` • groen `#4E9E36`")
    top_n_report = st.slider("Top N in rapport", 5, 50, 10, 1)
    include_quotes = st.checkbox("Citaten in rapport opnemen", value=True)
    include_logo = st.checkbox("ActiZ-logo tonen in rapport", value=True)
    ocr_enabled = st.checkbox("OCR proberen bij low-text (Azure)", value=True)

# ---------- Upload ----------
col1, col2 = st.columns(2)
with col1:
    old_file = st.file_uploader("📄 Originele versie", type=["pdf", "docx", "txt"], key="old")
with col2:
    new_file = st.file_uploader("📄 Nieuwe versie", type=["pdf", "docx", "txt"], key="new")
vision_file = st.file_uploader("🎯 ActiZ-visie (optioneel)", type=["pdf", "docx", "txt"], key="vision")

# --- run-status onthouden over reruns ---
if "run" not in st.session_state:
    st.session_state.run = False

if st.button("Analyse uitvoeren", width="stretch"):
    st.session_state.run = True

run = st.session_state.run

# ---------- Helpers ----------


def _df_to_badge_table(df, columns):
    """
    Render een compacte HTML-tabel met badges in kolom 'Kerngroep/Commissie'.
    """
    rows = []
    # kop
    head = "".join(f"<th style='text-align:left;padding:8px 10px;border-bottom:1px solid #eee;'>{html.escape(col)}</th>" for col in columns)
    rows.append(f"<tr>{head}</tr>")
    # body
    for _, r in df.iterrows():
        tds = []
        for col in columns:
            if col == "Kerngroep/Commissie":
                cell_html = _render_group_tags(r.get(col, "—"))
            else:
                cell_html = html.escape(str(r.get(col, "—")))
            tds.append(f"<td style='text-align:left;padding:8px 10px;border-bottom:1px solid #f2f2f2;vertical-align:top;'>{cell_html}</td>")
        rows.append(f"<tr>{''.join(tds)}</tr>")
    table = (
        "<div style='overflow:auto;border:1px solid #e6e6e6;border-radius:8px;'>"
        "<table style='border-collapse:collapse;width:100%;font-size:14px;'>"
        f"{''.join(rows)}"
        "</table></div>"
    )
    return table


@st.cache_data(show_spinner=False, ttl=3600, max_entries=64)
def _cached_load(file_bytes: bytes, filename: str) -> dict:
    return load_document(file_bytes, filename)

def _make_result_row(diff_summary: dict, vision_findings: Optional[dict]) -> dict:
    c = diff_summary.get("counts", {}) or {}
    row = {
        "oude_woorden": diff_summary.get("old_words", 0),
        "nieuwe_woorden": diff_summary.get("new_words", 0),
        "delta_woorden": diff_summary.get("delta_words", 0),
        "toegevoegd": c.get("added", 0),
        "verwijderd": c.get("removed", 0),
        "gewijzigd": c.get("changed", 0),
        "verplaatst": c.get("moved", 0),
    }
    if vision_findings:
        row["visie_themas_geanalyseerd"] = len(vision_findings.get("themes", []))
        row["visie_coverage"] = vision_findings.get("coverage_ratio", 0.0)
    return row

def _warn_low_text(meta: Dict[str, Any]) -> List[str]:
    if not meta: return []
    flags = []
    if meta.get("old_low_text"): flags.append("Origineel")
    if meta.get("new_low_text"): flags.append("Nieuw")
    return flags
    



# ---------- Rapport helpers ----------

def _safe_ai_summary(old_snip: str, new_snip: str, heading: str = "", page: str = "") -> str:
    try:
        txt = llm.summarize_change(old_snip or "", new_snip or "", heading_path=heading or "", page=str(page or ""))
        if txt and txt.strip():
            return txt.strip()
        return "AI niet geconfigureerd of geen antwoord."
    except Exception as e:
        return f"AI niet beschikbaar ({type(e).__name__})."


# Vaste CSS-klassennamen per afdeling (slugs)
GROUP_CLASS = {
    "Kerngroep Zorg Thuis": "zorg-thuis",
    "Kerngroep Revalidatie & Herstel": "revalidatie",
    "Kerngroep Wonen & Zorg": "wonen-zorg",
    "Commissie Arbeid": "arbeid",
    "Commissie Digitaal Denken en Doen": "digitaal",
    "ActiZ Jeugd": "jeugd",
}

def _render_group_tags(tag_string: str) -> str:
    """
    Converteert "Kerngroep/Commissie"-tekst (komma-gescheiden) naar
    gekleurde badges met CSS-klassen i.p.v. inline styles.
    """
    raw = (tag_string or "").strip()
    if not raw or raw == "—":
        return "<span class='tag default'>—</span>"

    tags = [t.strip() for t in raw.split(",") if t.strip()]
    spans = []
    for t in tags:
        cls = GROUP_CLASS.get(t, "default")
        spans.append(f"<span class='tag {cls}'>{t}</span>")
    return " ".join(spans)

def _docx_heading(p, text, size=16, color_hex="005F9E", bold=True):
    run = p.add_run(text)
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.color.rgb = RGBColor(0x00, 0x5F, 0x9E)

    # Veilig rPr + rFonts toevoegen (python-docx kan rPr None hebben)
    try:
        r_el = run._element
        rPr = r_el.get_or_add_rPr()             # <-- in plaats van rPr direct te benaderen
        # voeg (of hergebruik) rFonts en zet EastAsia font
        from docx.oxml import OxmlElement
        if rPr.rFonts is None:
            rFonts = OxmlElement('w:rFonts')
            rPr.append(rFonts)
        rPr.rFonts.set(qn('w:eastAsia'), "Verdana")
    except Exception:
        # fonts instellen is nice-to-have; nooit export breken
        pass


def _build_docx_report(path, app_title, logo_path, metrics, overview_rows,
                       vision_summary=None, top_n=10, include_quotes=True,
                       include_logo=True, old_name=None, new_name=None):
    doc = Document()
    section = doc.sections[0]
    # Header/Footer
    header = section.header
    header.paragraphs[0].text = app_title
    footer = section.footer
    pf = footer.paragraphs[0]
    today = datetime.now().strftime("%Y-%m-%d")
    filenames = " • ".join([n for n in [old_name, new_name] if n])
    pf.text = f"{filenames} • {today} • pagina "
    fld = OxmlElement('w:fldSimple'); fld.set(qn('w:instr'),'PAGE')
    pf.runs[0]._r.append(fld)

    # Titel
    if include_logo and logo_path and Path(logo_path).exists():
        try:
            doc.add_picture(logo_path, width=Inches(1.6))
            doc.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.LEFT
        except Exception:
            pass
    _docx_heading(doc.add_paragraph(), app_title, size=20)
    doc.add_paragraph("Automatisch gegenereerd rapport").italic = True
    if filenames:
        doc.add_paragraph(f"Bestanden: {filenames}")
    doc.add_paragraph(" ")

    # Samenvatting
    doc.add_paragraph().add_run("Samenvatting").bold = True
    tbl = doc.add_table(rows=0, cols=2)
    for k, v in metrics.items():
        row = tbl.add_row().cells
        row[0].text, row[1].text = str(k), str(v)
    doc.add_paragraph(" ")

    # Top N
    doc.add_paragraph().add_run(f"Top {top_n} wijzigingen").bold = True
    if overview_rows:
        for r in overview_rows[:top_n]:
            _docx_heading(doc.add_paragraph(), r.get("Paragraaf/Thema", "—"), size=14)
            doc.add_paragraph(r.get("Verschil/Impact", "")).style = doc.styles['List Bullet']
            if r.get("Locatie (A → B)"):
                doc.add_paragraph(f"Locatie: {r['Locatie (A → B)']}")
            if include_quotes and r.get("Versie A vs. Versie B (citaat)"):
                doc.add_paragraph("Citaat:").italic = True
                doc.add_paragraph(r["Versie A vs. Versie B (citaat)"])
            if r.get("Kerngroep/Commissie"):
                doc.add_paragraph(f"Kerngroep/Commissie: {r['Kerngroep/Commissie']}")
            doc.add_paragraph(" ")

    # Visie
    if vision_summary:
        doc.add_paragraph().add_run("Spiegeling aan ActiZ-visie").bold = True
        doc.add_paragraph(" • ".join(vision_summary))

    doc.save(path)

def _build_pdf_report(path, app_title, metrics, overview_rows, vision_summary=None,
                      top_n=10, logo_path="assets/actiz_logo.png",
                      include_quotes=True, include_logo=True,
                      old_name=None, new_name=None):
    # ReportLab wil een str-pad, geen Path-object
    path = str(path)

    styles = getSampleStyleSheet()
    styleH2 = styles['Heading2']; styleH2.textColor = colors.HexColor("#005F9E")
    styleH3 = styles['Heading3']; styleH3.textColor = colors.HexColor("#005F9E")
    styleN  = styles['Normal']

    doc = SimpleDocTemplate(path, pagesize=A4,
                            leftMargin=2*cm, rightMargin=2*cm,
                            topMargin=2*cm, bottomMargin=2*cm)
    story = []
    if include_logo and logo_path and Path(logo_path).exists():
        story.append(Image(logo_path, width=3.8*cm, height=1.1*cm))
        story.append(Spacer(1, 4))
    story.append(Paragraph(app_title, styles['Heading1']))
    story.append(Paragraph("Automatisch gegenereerd rapport", styleN))
    story.append(Spacer(1, 12))

    story.append(Paragraph("Samenvatting", styleH2))
    data = [[k, str(v)] for k, v in metrics.items()]
    story.append(Table(data))
    story.append(Spacer(1, 12))

    story.append(Paragraph(f"Top {top_n} wijzigingen", styleH2))
    for r in overview_rows[:top_n]:
        story.append(Paragraph(r.get("Paragraaf/Thema", "—"), styleH3))
        if r.get("Verschil/Impact"): story.append(Paragraph(f"Impact: {r['Verschil/Impact']}", styleN))
        if r.get("Locatie (A → B)"): story.append(Paragraph(f"Locatie: {r['Locatie (A → B)']}", styleN))
        if include_quotes and r.get("Versie A vs. Versie B (citaat)"):
            story.append(Paragraph(f"Citaat: {r['Versie A vs. Versie B (citaat)']}", styleN))
        story.append(Spacer(1, 6))

    if vision_summary:
        story.append(Paragraph("Spiegeling aan ActiZ-visie", styleH2))
        story.append(Paragraph(" • ".join(vision_summary), styleN))

    filenames = " • ".join([n for n in [old_name, new_name] if n])
    today = datetime.now().strftime("%Y-%m-%d")

    def _on_page(canv, doc_):
        canv.setFont("Helvetica", 8)
        canv.drawRightString(A4[0]-2*cm, 1.2*cm, f"{filenames} • {today} • pagina {doc_.page}")
        canv.setFont("Helvetica-Bold", 10)
        canv.setFillColor(colors.HexColor("#005F9E"))
        canv.drawString(2*cm, A4[1]-1.5*cm, app_title)
        canv.setFillColor(colors.black)

    doc.build(story, onFirstPage=_on_page, onLaterPages=_on_page)


# ---------- Main flow ----------
if run:
    if not old_file or not new_file:
        st.error("Upload minimaal de **originele** én **nieuwe** versie.")
        st.stop()

    timings: Dict[str, int] = {}

    # Bytes lezen
    with _timer(timings, "read_bytes"):
        try:
            old_bytes = old_file.getvalue()
            new_bytes = new_file.getvalue()
        except Exception as e:
            st.error(f"Kon bestanden niet lezen ({type(e).__name__}).")
            st.stop()

    # Parse (cache)
    with _timer(timings, "parse_docs"):
        try:
            old_doc = _cached_load(old_bytes, old_file.name)
            new_doc = _cached_load(new_bytes, new_file.name)
        except Exception as e:
            st.error(f"Parser-fout: {type(e).__name__}: {e}")
            st.caption("Tip: probeer het originele bronbestand (geen print-to-PDF) of kies V1 (tekstdiff).")
            st.stop()

    # --- Low-text detectie + optionele OCR via Azure DI (service + retry) ---
    def _is_pdf(name: str) -> bool:
        return name.lower().endswith(".pdf")

    def _looks_low_text(doc: dict) -> bool:
        meta_low = (doc.get("meta") or {}).get("low_text", False)
        few_chars = len((doc.get("text") or "")) < 200
        return bool(meta_low or few_chars)

    ocr_used = False
    need_ocr_old = ocr_enabled and _is_pdf(old_file.name) and _looks_low_text(old_doc)
    need_ocr_new = ocr_enabled and _is_pdf(new_file.name) and _looks_low_text(new_doc)

    if need_ocr_old or need_ocr_new:
        try:
            from actiz_analyzer.services.azure_di_service import AzureDIService
        except Exception:
            AzureDIService = None

        if AzureDIService is None:
            st.warning("OCR gewenst, maar de AzureDIService ontbreekt. Installeer azure-ai-documentintelligence en voeg de service toe.")
        elif not cfg.AZURE_DI_ENDPOINT or not cfg.AZURE_DI_KEY:
            st.warning("OCR gewenst, maar Azure DI is niet geconfigureerd (.env mist ENDPOINT/KEY).")
        else:
            with _timer(timings, "ocr"):
                with st.spinner("OCR uitvoeren via Azure…"):
                    try:
                        di = AzureDIService(cfg)
                        if need_ocr_old:
                            txt, meta = di.extract_text(old_bytes)
                            old_doc = {"text": txt, "meta": {**(old_doc.get("meta") or {}), **meta}}
                        if need_ocr_new:
                            txt, meta = di.extract_text(new_bytes)
                            new_doc = {"text": txt, "meta": {**(new_doc.get("meta") or {}), **meta}}
                        ocr_used = True
                        st.info("OCR toegepast via Azure Document Intelligence voor low-text document(en).")
                    except Exception as e:
                        st.warning(f"OCR mislukt: {type(e).__name__}: {e}. Doorgaan zonder OCR.")


    # Vergelijken (V2 voor PDF→PDF zonder OCR; anders V1)
    USE_V2 = True
    diff = None
    used_v2 = False
    low_text_flags: List[str] = []

    with _timer(timings, "compare"):
        try:
            is_pdf_pair = (not ocr_used) and _is_pdf(old_file.name) and _is_pdf(new_file.name)
            if USE_V2 and is_pdf_pair:
                from actiz_analyzer.compare_v2 import compare_documents_v2
                diff = compare_documents_v2(old_bytes, new_bytes)
                diff.setdefault("diff_preview", "")
                used_v2 = True
                low_text_flags = _warn_low_text((diff or {}).get("meta", {}) or {})
            else:
                diff = compare_texts(
                    old_doc["text"], new_doc["text"],
                    old_meta=old_doc.get("meta"), new_meta=new_doc.get("meta"),
                    move_threshold=0.90, change_threshold=0.75,
                )
        except Exception as e:
            st.warning(f"V2-vergelijking fout — val terug op V1. Details: {type(e).__name__}: {e}")
            diff = compare_texts(
                old_doc["text"], new_doc["text"],
                old_meta=old_doc.get("meta"), new_meta=new_doc.get("meta"),
                move_threshold=0.90, change_threshold=0.75,
            )

    if used_v2 and low_text_flags:
        st.info(
            f"🔎 Weinig tekst gedetecteerd in: **{' & '.join(low_text_flags)}**. "
            f"Dit wijst vaak op gescande/beeld-PDF’s. Overweeg OCR (Azure DI)."
        )
        
    # === labels voor modus en runtime (nodig voor badges) ===
    mode_label = "V2 PDF→PDF" if used_v2 else "V1 tekstdiff"
    mode_color = "#00A1B4"

    if ocr_used:
        cloud_label = "☁️ Azure OCR gebruikt"
        cloud_color = "#F9B000"   # geel
    else:
        cloud_label = "⚡ Lokaal"
        cloud_color = "#14AB78"   # groen


    # === Status-badges (lokaal/cloud + modus) ===
        st.markdown(f"""
        <div style="display:flex;gap:8px;margin:8px 6px 0 0;flex-wrap:wrap;">
          <span class="tag" style="background:{cloud_color}1A;border:1px solid {cloud_color};color:{cloud_color};">{cloud_label}</span>
          <span class="tag" style="background:{mode_color}1A;border:1px solid {mode_color};color:{mode_color};">{mode_label}</span>
        </div>
        """, unsafe_allow_html=True)

    # === AI-badge (env-check) ===
    def _ai_configured():
        req = ["AZURE_OPENAI_API_KEY", "AZURE_OPENAI_ENDPOINT", "OPENAI_API_VERSION", "AZURE_OPENAI_DEPLOYMENT"]
        missing = [k for k in req if not os.getenv(k)]
        return (len(missing) == 0, missing)

    ai_ok, ai_missing = _ai_configured()
    ai_color = "#14AB78" if ai_ok else "#A5A4A3"
    ai_label = "🧠 AI actief" if ai_ok else ("🧠 AI uit (" + ", ".join(ai_missing) + " ontbreekt)")
    st.markdown(
    f"<span class='tag' style='background:{ai_color}1A;border:1px solid {ai_color};color:{ai_color};'>{ai_label}</span>",
    unsafe_allow_html=True
    )  # ← dit sluit de call af (ontbrak)

    # 🧠 AI-verbinding testen
    with st.expander("🧠 AI-verbinding testen", expanded=False):
        st.caption("Check .env en doe een mini-samenvatting via Azure OpenAI.")

        col_a, col_b = st.columns([1, 1])
        with col_a:
            st.write("Configuratie (ingelezen):")
            st.code(
                "AZURE_OPENAI_ENDPOINT = " + str(os.getenv("AZURE_OPENAI_ENDPOINT", "—")) + "\n"
                "AZURE_OPENAI_DEPLOYMENT = " + str(os.getenv("AZURE_OPENAI_DEPLOYMENT", "—")) + "\n"
                "OPENAI_API_VERSION     = " + str(os.getenv("OPENAI_API_VERSION", "—")),
                language="text"
            )

        # 1) Health mini-call
        if st.button("Test AI-samenvatting (health)", key="btn_ai_health", width="stretch"):
            try:
                txt = llm.summarize_change(
                    "Oud: testzin voor healthcheck.",
                    "Nieuw: dezelfde testzin met kleine wijziging.",
                    heading_path="HEALTHCHECK",
                    page="0",
                )
                if txt and txt.strip():
                    st.success("✅ AI OK — antwoord: " + txt.strip()[:200])
                else:
                    st.warning("ℹ️ Geen antwoord: controleer key/endpoint/deploymentnaam in .env.")
            except Exception as e:
                st.error(f"❌ AI-fout: {type(e).__name__}: {e}")

        # 2) Optioneel: samenvat de 1e echte wijziging uit je diff
        if st.button("Samenvat 1e wijziging uit diff", key="btn_ai_firstdiff", width="stretch"):
            try:
                ch = (diff.get("changed_examples") or [])[:1]
                ad = (diff.get("added_examples")   or [])[:1]
                mv = (diff.get("moved_examples")   or [])[:1]
                sample = (ch or ad or mv)
                if not sample:
                    st.info("Geen voorbeeldwijziging gevonden in diff.")
                else:
                    it = sample[0]
                    old_snip = it.get("old_excerpt", it.get("excerpt", ""))
                    new_snip = it.get("new_excerpt", it.get("excerpt", ""))
                    txt = llm.summarize_change(
                        old_snip, new_snip,
                        heading_path=str(it.get("new_heading") or it.get("old_heading") or ""),
                        page=str(it.get("new_page") or it.get("old_page") or "")
                    )
                    st.write("**AI-samenvatting:**")
                    st.success((txt or "").strip() or "—")
            except Exception as e:
                st.error(f"❌ AI-fout op diff-sample: {type(e).__name__}: {e}")
    # ← GEEN extra ')' hier!


    # ==== SAMENVATTING ====
    st.subheader("📊 Versieverschillen")
    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Oude woorden", f"{diff.get('old_words',0):,}")
    k2.metric("Nieuwe woorden", f"{diff.get('new_words',0):,}")
    k3.metric("Δ woorden", f"{diff.get('delta_words',0):+,}")
    k4.metric("Paragrafen (oud → nieuw)", f"{diff.get('paragraphs_old','?')} → {diff.get('paragraphs_new','?')}")

    c_counts = diff.get("counts", {}) or {}
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Toegevoegd", c_counts.get("added", 0))
    m2.metric("Verwijderd", c_counts.get("removed", 0))
    m3.metric("Gewijzigd", c_counts.get("changed", 0))
    m4.metric("Verplaatst", c_counts.get("moved", 0))

    # ==== VISIE (optioneel) ====
    vision_findings, advice_md, summary_lines = None, None, None
    if vision_file is not None:
        with _timer(timings, "vision"):
            with st.spinner("Visie spiegelen…"):
                try:
                    vis_bytes = vision_file.getvalue()
                    vision_doc = _cached_load(vis_bytes, vision_file.name)
                    vision_findings = compare_with_vision(new_doc["text"], vision_doc["text"])
                    advice_md = generate_advice(diff, vision_findings)
                    summary_lines = build_summary_lines(diff, vision_findings)
                except Exception as e:
                    st.warning(f"Visiespiegeling overgeslagen (fout: {type(e).__name__}: {e})")
  
    # === VOLLEDIGE TABEL VOLGENS MARTIJN ===
    full_rows = build_full_table(
        diff,
        vision_findings,
        include_removed=False,
        use_ai_summaries=ai_ok,   # alleen AI als env OK is
    )

    st.markdown("### 🧱 Volledige tabel (concept)")
    if full_rows:
        df_full = pd.DataFrame(full_rows)
        desired_cols = [
            "nummer","kerngroepen/commissies","type",
            "paragraaf oud","tekst oud","ai samenvatting oud",
            "paragraaf nieuw","tekst nieuw","ai samenvatting nieuw",
            "visie over dit standpunt","terugkoppeladvies"
        ]
        show_cols = [c for c in desired_cols if c in df_full.columns] + [c for c in df_full.columns if c not in desired_cols]
        st.dataframe(df_full[show_cols], width="stretch")
    else:
        st.info("Geen rijen voor de volledige tabel (mogelijk geen changed/moved/added gedetecteerd).")



    # ==== OVERVIEW ====
    # toggle om de hele sectie aan/uit te zetten
    df_overview_for_export = None
    show_overview = st.toggle("Toon 'Overzicht (concept)'", value=False)

    if show_overview:
        st.subheader("🧭 Overzicht (concept)")
        rows = build_overview_rows(diff, vision_findings)

        # Verrijk overview-rijen met AI-samenvatting (veilig, met fallback-tekst)
        def _ai_cols_for_rows(rows_in: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
            out = []
            for r in rows_in:
                kind = r.get("_kind", "")
                old_snip = r.get("_old_plain", "")
                new_snip = r.get("_new_plain", "")
                heading = r.get("Paragraaf/Thema") or ""
                s_old, s_new = summarize_pair(kind, old_snip, new_snip, heading=heading, page="", use_ai=ai_ok)
                r["AI samenvatting oud"] = s_old or "—"
                r["AI samenvatting nieuw"] = s_new or "—"
                out.append(r)
            return out

        rows = _ai_cols_for_rows(rows)

        if rows:
            df_overview = pd.DataFrame(rows)

            # Zorg dat de kolom altijd bestaat
            if "Kerngroep/Commissie" not in df_overview.columns:
                df_overview["Kerngroep/Commissie"] = ""

            # === Filter boven de tabel (multiselect) ===
            def _split_groups(val: str) -> list[str]:
                return [s.strip() for s in str(val or "").split(",") if s.strip() and s.strip() != "—"]

            all_groups = sorted({g for cell in df_overview["Kerngroep/Commissie"].fillna("") for g in _split_groups(cell)})

            sel_groups = st.multiselect(
                "Filter op kerngroep/commissie",
                options=all_groups,
                default=[],
                help="Toon alleen rijen die (minstens) één van deze groepen bevatten."
            )

            if sel_groups:
                mask = df_overview["Kerngroep/Commissie"].apply(lambda cell: any(g in _split_groups(cell) for g in sel_groups))
                df_view = df_overview[mask].reset_index(drop=True)
            else:
                df_view = df_overview.copy()

            # Vaste kolomvolgorde, incl. AI kolommen
            preferred_cols = [
                "Paragraaf/Thema",
                "Locatie (A → B)",
                "Kerngroep/Commissie",
                "Verschil/Impact",
                "Afwijking t.o.v. ActiZ-visie",
                "AI samenvatting oud",
                "AI samenvatting nieuw",
                "_kind",
                "diff_html",
            ]
            show_cols = [c for c in preferred_cols if c in df_view.columns] + [c for c in df_view.columns if c not in preferred_cols]
            st.dataframe(df_view[show_cols], width="stretch")

            # --- Tabel met badges (HTML) ---
            badge_cols = [
                "Paragraaf/Thema",
                "Locatie (A → B)",
                "Kerngroep/Commissie",
                "Verschil/Impact",
                "Afwijking t.o.v. ActiZ-visie",
                "_kind",
            ]
            badge_cols = [c for c in badge_cols if c in df_view.columns]  # safety

            st.markdown("#### 📋 Tabel (met badges)")
            st.markdown(_df_to_badge_table(df_view[badge_cols], badge_cols), unsafe_allow_html=True)

            # Scanbare kaarten volgen dezelfde (gefilterde) set
            st.markdown("#### 🔎 Scanbaar overzicht")
            for _, r in df_view.iterrows():
                st.markdown(
                    f"""
        <div class="actiz-card">
          <div class="actiz-header">{r['Paragraaf/Thema']}</div>
          <div class="actiz-sub">{r.get('Locatie (A → B)','—')} • {r.get('Verschil/Impact','')}</div>
          <div style="margin-top:6px;line-height:1.4;">{r.get('diff_html','')}</div>
          <div class="actiz-group">{_render_group_tags(r.get('Kerngroep/Commissie','—'))}</div>
        </div>
        """,
                    unsafe_allow_html=True,
                )

            st.markdown("### 🔬 Uitgewerkt")
            max_items = st.slider("Max. aantal uitgewerkte items", 5, 50, 8, 1)
            for _, r in df_view.head(max_items).iterrows():
                old_p = r.get("_old_plain", "")
                new_p = r.get("_new_plain", "")
                if not (old_p or new_p):
                    continue
                html = _inline_diff(old_p, new_p)
                st.markdown(
                    f"**{r['Paragraaf/Thema']}** — {r.get('Locatie (A → B)','—')}<br>{html}",
                    unsafe_allow_html=True,
                )

            # Export gebruikt de volledige (ongefilterde) set
            df_overview_for_export = df_overview.copy()
        else:
            st.info("Nog geen opvallende verschillen gevonden.")




    with st.expander("🔎 Diff-preview (afgekort)"):
        st.code(diff.get("diff_preview") or "(Geen diff beschikbaar)")

    if vision_findings:
        st.subheader("🎯 Spiegeling aan ActiZ-visie")
        st.write(" • ".join(summary_lines or []))
        st.subheader("📝 Concept-terugkoppeladvies (ActiZ-stijl)")
        st.markdown(advice_md or "")

    # ==== EXPORT ====
    st.subheader("💾 Export")

    # Data voor exports
    results_row = _make_result_row(diff, vision_findings)
    df_summary = pd.DataFrame([results_row])

    # Zorg dat export-overzicht vaste kolommen heeft
    required_cols = [
        "Paragraaf/Thema", "Locatie (A → B)", "Versie A vs. Versie B (citaat)",
        "Verschil/Impact", "Afwijking t.o.v. ActiZ-visie",
        "Concept Terugkoppeladvies", "Kerngroep/Commissie",
        "AI samenvatting oud", "AI samenvatting nieuw"
    ]
    if df_overview_for_export is not None:
        for c in required_cols:
            if c not in df_overview_for_export.columns:
                df_overview_for_export[c] = ""
        ordered = [c for c in required_cols if c in df_overview_for_export.columns]
        other = [c for c in df_overview_for_export.columns if c not in ordered]
        df_overview_for_export = df_overview_for_export[ordered + other].fillna("")

    out_dir = Path("data/output")
    out_dir.mkdir(parents=True, exist_ok=True)
    out_xlsx = out_dir / "result.xlsx"

    with _timer(timings, "export_excel"):
        with pd.ExcelWriter(out_xlsx, engine="openpyxl") as writer:
            df_summary.to_excel(writer, index=False, sheet_name="samenvatting")
            pd.DataFrame({"diff_preview": [diff.get("diff_preview", "")]}).to_excel(
                writer, index=False, sheet_name="diff_preview"
            )
            if full_rows:
                pd.DataFrame(full_rows).to_excel(writer, index=False, sheet_name="tabel_martijn")
            if df_overview_for_export is not None:
                df_overview_for_export.to_excel(writer, index=False, sheet_name="overzicht")
            if vision_findings:
                pd.DataFrame(vision_findings.get("themes", [])).to_excel(
                    writer, index=False, sheet_name="visiespiegeling"
                )

            # 👇 voeg dit toe
            if timings:
                pd.DataFrame(
                    sorted(timings.items(), key=lambda kv: kv[1]),
                    columns=["stap", "ms"]
                ).to_excel(writer, index=False, sheet_name="timings")
            
    with open(out_xlsx, "rb") as f:
        st.download_button(
            label="⬇️ Download Excel",
            data=f.read(),
            file_name="result.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            width="stretch",
        )
    st.success(f"Excel gereed: `{out_xlsx.as_posix()}`")
    # ---- DOCX-rapport ----
    metrics = {
        "Oude woorden": diff.get("old_words", 0),
        "Nieuwe woorden": diff.get("new_words", 0),
        "Δ woorden": diff.get("delta_words", 0),
        "Paragrafen (oud → nieuw)": f"{diff.get('paragraphs_old','?')} → {diff.get('paragraphs_new','?')}",
        "Toegevoegd": c_counts.get("added", 0),
        "Verwijderd": c_counts.get("removed", 0),
        "Gewijzigd": c_counts.get("changed", 0),
        "Verplaatst": c_counts.get("moved", 0),
    }
    rows_for_docx = []
    if df_overview_for_export is not None:
        rows_for_docx = df_overview_for_export.fillna("").to_dict("records")

    out_docx = out_dir / "rapport.docx"
    try:
        _build_docx_report(
            out_docx,
            app_title="ActiZ Document Analyzer — Rapport",
            logo_path="assets/actiz_logo.png",
            metrics=metrics,
            overview_rows=rows_for_docx,
            vision_summary=(summary_lines if vision_findings else None),
            top_n=top_n_report,
            include_quotes=include_quotes,
            include_logo=include_logo,
            old_name=old_file.name if old_file else None,
            new_name=new_file.name if new_file else None,
        )
        with open(out_docx, "rb") as f:
            st.download_button(
                label="⬇️ Download Word-rapport",
                data=f.read(),
                file_name="rapport_actiz.docx",
                mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                width="stretch",
            )
    except Exception as e:
        st.warning(f"Kon DOCX-rapport niet genereren ({type(e).__name__}: {e}).")

    # ---- PDF-rapport ----
    out_pdf = out_dir / "rapport.pdf"
    try:
        _build_pdf_report(
            out_pdf,
            app_title="ActiZ Document Analyzer — Rapport",
            metrics=metrics,
            overview_rows=rows_for_docx,
            vision_summary=(summary_lines if vision_findings else None),
            top_n=top_n_report,
            logo_path="assets/actiz_logo.png",
            include_quotes=include_quotes,
            include_logo=include_logo,
            old_name=old_file.name if old_file else None,
            new_name=new_file.name if new_file else None,
        )
        with open(out_pdf, "rb") as f:
            st.download_button(
                label="⬇️ Download PDF-rapport",
                data=f.read(),
                file_name="rapport_actiz.pdf",
                mime="application/pdf",
                width="stretch",
            )
    except Exception as e:
        st.warning(f"Kon PDF-rapport niet genereren ({type(e).__name__}: {e}).")

    # Timings
    with st.expander("⏱️ Timings (ms)"):
        st.json(timings)

else:
    st.info("Upload 2 documenten (en optioneel de ActiZ-visie) en klik **Analyse uitvoeren**.")
