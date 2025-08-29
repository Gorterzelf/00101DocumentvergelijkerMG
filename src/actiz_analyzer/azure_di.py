# src/actiz_analyzer/azure_di.py
from typing import Tuple, Dict, Any
from azure.ai.documentintelligence import DocumentIntelligenceClient
from azure.core.credentials import AzureKeyCredential

def extract_via_azure_di(pdf_bytes: bytes, *, endpoint: str, key: str) -> Tuple[str, Dict[str, Any]]:
    """
    OCR/Read extractie via Azure Document Intelligence (prebuilt-read).
    Return: (plain_text, meta)
    """
    if not endpoint or not key:
        raise ValueError("Azure DI endpoint/key ontbreken")

    client = DocumentIntelligenceClient(endpoint=endpoint, credential=AzureKeyCredential(key))

    # prebuilt-read analyse
    poller = client.begin_analyze_document(
        model_id="prebuilt-read",
        analyze_request={"bytes_source": pdf_bytes},
    )
    result = poller.result()

    # Bouw tekst op per pagina → per regel
    lines = []
    for page in result.pages or []:
        for line in page.lines or []:
            if line.content:
                lines.append(line.content)

    text = "\n".join(lines).strip()

    meta = {
        "source": "azure_di",
        "pages": len(result.pages or []),
        "language": (result.languages[0].locale if getattr(result, "languages", None) else None),
        "low_text": False,  # na OCR niet meer low-text
    }
    return text, meta
