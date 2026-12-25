import os
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
ARTICLES_DIR = ROOT_DIR / "articles"
MANIFEST_PATH = ARTICLES_DIR / "manifest.json"
LOG_DIR = Path(os.getenv("LOG_DIR", ROOT_DIR / "logs"))

ZENDESK_BASE_URL = os.getenv("ZENDESK_BASE_URL", "https://support.optisigns.com").rstrip("/")
ZENDESK_LOCALE = os.getenv("ZENDESK_LOCALE", "en-us")
REQUEST_TIMEOUT_SECONDS = int(os.getenv("REQUEST_TIMEOUT_SECONDS", 30))
MAX_RETRIES = int(os.getenv("MAX_RETRIES", 3))