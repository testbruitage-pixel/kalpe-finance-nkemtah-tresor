from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

from app.core.features import build_frame
from app.core.textnorm import clean_label

MODEL_FILE = "categorizer.joblib"

TRANSPORT_OPERATORS = (
    "dem dikk", "ddd", "aftu", "tata", "ter", "brt", "senbus", "car rapide", "ndiaga ndiaye",
    "yango", "heetch", "taxi", "clando", "jakarta",
)
LEXICON_THRESHOLD = 0.9
LEXICON_CONFIDENCE = 0.8


def is_transport_operator(libelle: str) -> bool:
    text = f" {clean_label(libelle)} "
    return any(f" {name} " in text for name in TRANSPORT_OPERATORS)


class Categorizer:
    def __init__(self, bundle: dict):
        self.vectorizer = bundle["vectorizer"]
        self.clf = bundle["clf"]
        self.type_vectorizer = bundle["type_vectorizer"]
        self.type_clf = bundle["type_clf"]
        self.version = bundle.get("version", "?")

    def infer_types(self, df: pd.DataFrame) -> pd.Series:
        missing = df["type_operation"].isna()
        if not missing.any():
            return df["type_operation"]
        text = (df.loc[missing, "libelle"].fillna("").map(clean_label) + " sens_" + df.loc[missing, "sens"]
                + " src_" + df.loc[missing, "source"].str.replace(" ", "_"))
        types = df["type_operation"].copy()
        types.loc[missing] = self.type_clf.predict(self.type_vectorizer.transform(text))
        return types

    def predict(self, df: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
        proba = self.clf.predict_proba(self.vectorizer.transform(build_frame(df)))
        best = proba.argmax(axis=1)
        cats = self.clf.classes_[best].astype(object)
        confs = proba[np.arange(len(best)), best]
        for i, (libelle, sens) in enumerate(zip(df["libelle"].fillna(""), df["sens"])):
            if sens == "debit" and confs[i] < LEXICON_THRESHOLD and is_transport_operator(libelle):
                cats[i], confs[i] = "TRANSP", max(confs[i], LEXICON_CONFIDENCE)
        return cats, confs


@lru_cache(maxsize=1)
def load_categorizer(models_dir: str) -> Categorizer:
    path = Path(models_dir) / MODEL_FILE
    if not path.exists():
        raise FileNotFoundError(f"{path} introuvable : lancer `python -m ml.train_categorizer`")
    return Categorizer(joblib.load(path))
