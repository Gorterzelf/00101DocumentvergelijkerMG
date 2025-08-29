# 📘 ActiZ Document Analyzer

## 🔎 Overzicht
De **ActiZ Document Analyzer** vergelijkt twee versies van documenten (PDF, DOCX of TXT) in ActiZ-huisstijl.  
De tool ondersteunt:
- **Verschillen detecteren**: toegevoegd, verwijderd, gewijzigd, verplaatst.
- **OCR fallback** via Azure Document Intelligence (voor gescande PDF’s).
- **Visiespiegeling**: nieuwe documenten vergelijken met ActiZ-visiedocumenten.
- **Exporteerbaar** naar **Excel**, **Word (DOCX)** en **PDF** rapporten.
- Rapporten met **kop/voettekst** (bestandsnamen, datum, paginanummers).

---

## ⚙️ Installatie

### 1. Repo clonen
```bash
git clone https://github.com/Gorterzelf/Documentvergelijker.git
cd Documentvergelijker
```

### 2. Virtuele omgeving
```bash
python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
```

### 3. Requirements
- **Runtime** (voor gebruik):  
  ```bash
  pip install -r requirements/base.txt
  ```
- **Development** (incl. tooling):  
  ```bash
  pip install -r requirements/dev.txt
  ```

### 4. Configuratie
Maak een `.env` bestand (gebaseerd op `.env.example`):

```env
# Azure Document Intelligence (OCR)
AZURE_DOCUMENT_INTELLIGENCE_ENDPOINT=https://<your-resource>.cognitiveservices.azure.com/
AZURE_DOCUMENT_INTELLIGENCE_KEY=xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx

# Timeouts / retries
REQUEST_TIMEOUT=60
MAX_RETRIES=3
RETRY_BACKOFF_SECONDS=1.5
```

### 5. Pre-commit hooks
Voor consistente codekwaliteit:
```bash
pre-commit install
```

---

## 🚀 Gebruik

Start de Streamlit-app:
```bash
streamlit run streamlit_app.py
```

### Stappen in de UI
1. Upload **origineel** en **nieuw** document.  
2. (Optioneel) Upload een **ActiZ-visiedocument**.  
3. Stel in de sidebar in:
   - Filter op kerngroep/commissie
   - Rapport-opties: Top N, citaten, logo tonen
   - OCR fallback aan/uit
4. Klik **Analyse uitvoeren**.  
5. Bekijk resultaten:
   - Metrics (woorden, paragrafen, counts)
   - Overzicht + diff-preview
   - Visiespiegeling + conceptadvies
6. Download: **Excel**, **Word**, **PDF** rapporten.

---

## 📂 Projectstructuur
```
src/
  actiz_analyzer/
    config.py              # Config laden uit .env
    loaders.py             # Document inlezen/parsen
    differ.py              # Tekstvergelijking V1
    compare_v2.py          # PDF→PDF vergelijker
    vision_compare.py      # Spiegeling met visie
    advice.py              # Concept-adviesgenerator
    postprocess.py         # Overzicht / formatting
    services/
      azure_di_service.py  # OCR service (retry/backoff)
```

---

## 📂 Output
- **Excel** (`result.xlsx`):
  - Samenvatting
  - Diff-preview
  - Overzicht
  - Visiespiegeling (indien aanwezig)
- **Word** (`rapport_actiz.docx`):
  - Titelpagina, samenvatting, Top N, visie
  - Kop/voettekst met bestandsnamen, datum, paginanummers
- **PDF** (`rapport_actiz.pdf`):
  - Zelfde inhoud en stijl als Word

---

## ✅ Status (wat hebben we al?)
- ✔️ V1 tekstdiff (TXT/DOCX)  
- ✔️ V2 PDF→PDF vergelijker  
- ✔️ OCR fallback via Azure DI  
- ✔️ Timings per stap  
- ✔️ Low-text detectie  
- ✔️ Export naar Excel/Word/PDF  
- ✔️ Rapport-opties in UI (Top N, citaten, logo)  
- ✔️ Kop/voettekst met bestandsnamen/datum/paginanummers  
- ✔️ Config-module + retry/backoff service  
- ✔️ Requirements opgesplitst (base/dev)  
- ✔️ Pre-commit (black, isort, flake8)  

---

## 🧪 Testen
- **Rooktest V1** (`tests_smoke.py`):
  ```bash
  pytest -q
  ```
- **Manueel** (uploaden in Streamlit):
  - TXT + TXT
  - DOCX + DOCX
  - PDF + PDF met tekst (V2)
  - PDF + PDF low-text (OCR aan/uit)
  - Rapportopties variëren (Top N, citaten uit)

---

## 🛣️ Roadmap

### Korte termijn
- [ ] Extra tests (pytest) voor V2 en OCR
- [ ] Logging/export timings (CSV/DB)
- [ ] Rapport polish (stijlen tabellen, visuele diffs in Word/PDF)
- [ ] indeling naar ActiZ kerngroepen en commissies
- [ ] apart overzicht met alle numerieke wijzigingen

### Middellange termijn
- [ ] Multi-user mode (delen resultaten)
- [ ] Configurable thresholds (similarity, move/change)

### Lange termijn
- [ ] Sectorbrede analysetool (zorgakkoorden, HLO’s)
- [ ] AI-samenvattingen / aanbevelingen
- [ ] Azure-deployment (identity, governance, kostenbewaking)
