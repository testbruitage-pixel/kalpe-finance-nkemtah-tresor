import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")

DATABASE_URL = os.environ.get("DATABASE_URL", "postgresql+psycopg://kalpe:kalpe@localhost:5432/kalpe")
SECRET_KEY = os.environ.get("SECRET_KEY", "")
if not SECRET_KEY:
    raise RuntimeError("SECRET_KEY manquant : copier .env.example en .env et le renseigner")

MODELS_DIR = ROOT / "ml" / "models"
DATA_DIR = Path(os.environ.get("DATA_DIR", ROOT / "data" / "kalpe_datasets"))
if not DATA_DIR.is_absolute():
    DATA_DIR = ROOT / DATA_DIR

MAX_UPLOAD_BYTES = 2 * 1024 * 1024

GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-3-flash-preview").strip() or "gemini-3-flash-preview"
OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY", "").strip()
OPENAI_MODEL = os.environ.get("OPENAI_MODEL", "gpt-4.1-mini").strip() or "gpt-4.1-mini"
