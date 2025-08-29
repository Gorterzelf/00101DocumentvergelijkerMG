# src/actiz_analyzer/services/azure_di_service.py
from __future__ import annotations
from typing import Tuple, Dict, Any
import time

from azure.ai.documentintelligence import DocumentIntelligenceClient
from azure.core.credentials import AzureKeyCredential
from azure.core.exceptions import ServiceRequestError, HttpResponseError

from actiz_analyzer.config import AppConfig

class AzureDIService:
    def __init__(self, cfg: AppConfig):
        if not cfg.AZURE_DI_ENDPOINT or not cfg.AZURE_DI_KEY:
            raise ValueError("Azure DI endpoint/key ontbreken in config")
        self.cfg = cfg
        self.client = DocumentIntelligenceClient(
            endpoint=cfg.AZURE_DI_ENDPOINT,
            credential=AzureKeyCredential(cfg.AZURE_DI_KEY),
        )

    def extract_text(self, pdf_bytes: bytes) -> Tuple[str, Dict[str, Any]]:
        """
        OCR/Read extractie via Azure Document Intelligence (prebuilt-read).
        Retourneert (plain_text, meta).
        Met eenvoudige retry/backoff bij netwerk/5xx-fouten.
        """
        attempt = 0
        last_exc: Exception | None = None
        while attempt < self.cfg.MAX_RETRIES:
            try:
                poller = self.client.begin_analyze_document(
                    model_id="prebuilt-read",
                    analyze_request={"bytes_source": pdf_bytes},
                    # timeout alleen op request laag (poller heeft eigen timeout)
                    timeout=self.cfg.REQUEST_TIMEOUT,
                )
                result = poller.result()  # kan ook HttpResponseError gooien
                lines: list[str] = []
                for page in result.pages or []:
                    for line in page.lines or []:
                        if line.content:
                            lines.append(line.content)
                text = "\n".join(lines).strip()
                meta = {
                    "source": "azure_di",
                    "pages": len(result.pages or []),
                    "language": (result.languages[0].locale if getattr(result, "languages", None) else None),
                    "low_text": False,
                }
                return text, meta
            except (ServiceRequestError, HttpResponseError) as e:
                last_exc = e
                attempt += 1
                if attempt >= self.cfg.MAX_RETRIES:
                    break
                time.sleep(self.cfg.RETRY_BACKOFF_SECONDS * attempt)
        # alles faalde
        raise RuntimeError(f"OCR mislukt na {self.cfg.MAX_RETRIES} pogingen: {type(last_exc).__name__}: {last_exc}")
