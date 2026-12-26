from __future__ import annotations

import numpy as np
import pandas as pd

CATEGORIES_FESTIVES = ("FAMILLE", "HABILL", "ALIM")


def naive_last(hist: pd.DataFrame) -> pd.Series:
    return hist.iloc[:, -1]


def mean_last(hist: pd.DataFrame, k: int = 3) -> pd.Series:
    return hist.iloc[:, -k:].mean(axis=1)


def median_last(hist: pd.DataFrame, k: int = 6) -> pd.Series:
    return hist.iloc[:, -k:].median(axis=1)


def seasonal_naive(hist: pd.DataFrame, target_month: str) -> pd.Series:
    prev = str(pd.Period(target_month, "M") - 12)
    return hist[prev] if prev in hist.columns else hist.iloc[:, -1]


def robust_median(hist: pd.DataFrame, festive_months: set[str], k: int = 6) -> pd.Series:
    cats = hist.index.get_level_values("categorie")
    ordinary = [m for m in hist.columns if m not in festive_months]
    result = hist.iloc[:, -k:].median(axis=1)
    festive_rows = np.isin(cats, CATEGORIES_FESTIVES)
    if ordinary:
        result[festive_rows] = hist.loc[festive_rows, ordinary[-k:]].median(axis=1)
    return result


def monthly_matrix(tx: pd.DataFrame, months: list[str], users: list, categories: list[str]) -> pd.DataFrame:
    grouped = tx.groupby(["user_id", "categorie", "mois"]).montant_fcfa.sum()
    full = pd.MultiIndex.from_product([users, categories], names=["user_id", "categorie"])
    matrix = grouped.unstack("mois").reindex(index=full, columns=months).fillna(0.0)
    return matrix


def wape(actual: pd.Series, predicted: pd.Series) -> float:
    denom = actual.abs().sum()
    return float((actual - predicted).abs().sum() / denom) if denom else float("nan")
