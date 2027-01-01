import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = Path(os.environ.get("DATA_DIR", ROOT / "data" / "kalpe_datasets"))
if not DATA_DIR.is_absolute():
    DATA_DIR = ROOT / DATA_DIR
PROCESSED = ROOT / "data" / "processed"
MODELS = ROOT / "ml" / "models"
PREDICTIONS = ROOT / "predictions"
REPORTS = ROOT / "ml" / "resultats"

SEED = 42

for folder in (PROCESSED, MODELS, PREDICTIONS, REPORTS):
    try:
        folder.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
