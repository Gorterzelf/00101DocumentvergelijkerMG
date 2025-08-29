from dataclasses import dataclass
from dotenv import load_dotenv
import os

@dataclass
class AppConfig:
    AZURE_DI_ENDPOINT: str | None
    AZURE_DI_KEY: str | None
    REQUEST_TIMEOUT: int
    MAX_RETRIES: int

def get_config() -> AppConfig:
    load_dotenv()
    return AppConfig(
        AZURE_DI_ENDPOINT=os.getenv("AZURE_DOCUMENT_INTELLIGENCE_ENDPOINT"),
        AZURE_DI_KEY=os.getenv("AZURE_DOCUMENT_INTELLIGENCE_KEY"),
        REQUEST_TIMEOUT=int(os.getenv("REQUEST_TIMEOUT", "60")),
        MAX_RETRIES=int(os.getenv("MAX_RETRIES", "3")),
    )
