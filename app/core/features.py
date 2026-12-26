from __future__ import annotations

import math

import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.feature_extraction.text import CountVectorizer, TfidfVectorizer

from app.core.textnorm import clean_label


def amount_bucket(amount: float) -> int:
    return int(math.log(max(float(amount), 1.0), 1.5))


def meta_tokens(row) -> str:
    hour = row.date_heure.hour
    bucket = amount_bucket(row.montant_fcfa)
    return " ".join([
        f"op_{row.type_operation}",
        f"sens_{row.sens}",
        f"src_{row.source.replace(' ', '_')}",
        f"amt_{bucket}",
        f"op_{row.type_operation}_amt_{bucket}",
        f"h_{hour // 3}",
        f"op_{row.type_operation}_h_{hour // 3}",
    ])


def build_frame(df: pd.DataFrame) -> pd.DataFrame:
    return pd.DataFrame({
        "texte": df["libelle"].fillna("").map(clean_label),
        "meta": [meta_tokens(r) for r in df.itertuples(index=False)],
    }, index=df.index)


def build_vectorizer() -> ColumnTransformer:
    return ColumnTransformer([
        ("mots", TfidfVectorizer(ngram_range=(1, 2), min_df=2, sublinear_tf=True), "texte"),
        ("car", TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 5), min_df=3,
                                sublinear_tf=True, max_features=300_000), "texte"),
        ("meta", CountVectorizer(token_pattern=r"\S+", binary=True), "meta"),
    ])
