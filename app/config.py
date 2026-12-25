"""Configuration lue dans l'environnement (fichier .env en local, ignoré par Git)."""
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")

DATABASE_URL = os.environ.get("DATABASE_URL", "postgresql+psycopg://kalpe:kalpe@localhost:5432/kalpe")
SECRET_KEY = os.environ.get("SECRET_KEY", "")
if not SECRET_KEY:
    raise RuntimeError("SECRET_KEY manquant : copier .env.example en .env et le renseigner")

MODELS_DIR = ROOT / "models"
DATA_DIR = Path(os.environ.get("DATA_DIR", ROOT / "data" / "kalpe_datasets"))
if not DATA_DIR.is_absolute():
    DATA_DIR = ROOT / DATA_DIR

# Taille maximale d'un relevé importé (le cahier des charges vise 1 000 lignes).
MAX_UPLOAD_BYTES = 2 * 1024 * 1024
