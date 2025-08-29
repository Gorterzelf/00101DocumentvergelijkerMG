# 📑 ActiZ Documentvergelijker

Een tool ontwikkeld binnen ActiZ om **beleidsdocumenten te vergelijken**, verschillen te analyseren en resultaten te presenteren in **ActiZ-huisstijl**.  
Gebouwd met **Python + Streamlit**, en uitbreidbaar met **Azure Document Intelligence (OCR)** en **Azure OpenAI**.

---

## 🚀 Functionaliteit (versie 1.0)

- **Documentvergelijking**
  - Vergelijk PDF, DOCX en TXT-bestanden.
  - Detectie van wijzigingen: *toegevoegd, verwijderd, verplaatst, gewijzigd*.
  - Context: paginanummers, headings en alinea’s.
  - Diff-preview (afgekort).

- **UI & Rapportage**
  - Streamlit-webapplicatie (met ActiZ-kleuren en logo).
  - Overzichtstabel met kolommen: thema, locatie, verschil/impact, visie-afwijking, kerngroep/commissie.
  - **Badges per kerngroep/commissie** in ActiZ-kleuren (zorg thuis, wonen & zorg, arbeid, digitaal, jeugd, revalidatie).
  - Scanbare kaartweergave en uitgewerkte voorbeelden.
  - **Filter boven de tabel** om rijen per kerngroep/commissie te selecteren.
  - Export naar **Excel (met timings-tab)**, **Word** en **PDF** in ActiZ-stijl.

- **OCR & AI (optioneel)**
  - OCR fallback via **Azure Document Intelligence** (voor scan-PDF’s).
  - Adviesgenerator en polish via **Azure OpenAI GPT** (experimenteel).

---

## 🛠️ Installatie

1. Clone deze repo:
   ```bash
   git clone https://github.com/Gorterzelf/00101DocumentvergelijkerMG.git
   cd 00101DocumentvergelijkerMG
   ```

2. Maak een virtuele omgeving en installeer requirements:
   ```bash
   python -m venv venv
   venv\Scripts\activate  # Windows
   pip install -r requirements.txt
   ```

3. Start de app:
   ```bash
   streamlit run streamlit_app.py
   ```

---

## 🔑 Configuratie

Maak een `.env` bestand met o.a.:

```ini
AZURE_DOCUMENT_INTELLIGENCE_ENDPOINT=https://<resource>.cognitiveservices.azure.com/
AZURE_DOCUMENT_INTELLIGENCE_KEY=<key>
AZURE_OPENAI_API_KEY=<key>
AZURE_OPENAI_ENDPOINT=https://<resource>.openai.azure.com/
OPENAI_API_VERSION=2024-02-15-preview
AZURE_OPENAI_DEPLOYMENT=gpt-4o
```

OCR en AI-functionaliteit werken alleen als de bijbehorende sleutels zijn ingesteld.

---

## 🧭 Roadmap

- ✅ Versie 1.0: basisvergelijker met ActiZ-stijl, kerngroepbadges, filter, exports.
- 🔄 Volgende stappen:
  - Testcases en validatie op HLO-documenten.
  - Meer slimme detectie van kerngroepen (synoniemen, context).
  - Rapportage uitbreiden met kleur-badges in Word/PDF.
  - Demo-versie klaarzetten voor ActiZ-teams.
  - Cloud-deployment (Azure Web App + AAD-login).

---

## 👥 Credits

Gemaakt door Martijn Gorter (ActiZ) met ChatGPT-assistentie, binnen het project *Digitale Innovatie & Data*.  
