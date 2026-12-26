from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

from app.core.features import build_frame
from app.core.textnorm import clean_label

MODEL_FILE = "categorizer.joblib"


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
        return self.clf.classes_[best], proba[np.arange(len(best)), best]


@lru_cache(maxsize=1)
def load_categorizer(models_dir: str) -> Categorizer:
    path = Path(models_dir) / MODEL_FILE
    if not path.exists():
        raise FileNotFoundError(f"{path} introuvable : lancer `python -m ml.train_categorizer`")
    return Categorizer(joblib.load(path))
