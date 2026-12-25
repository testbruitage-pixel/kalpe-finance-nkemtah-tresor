"""Méthodes de prévision des dépenses du mois suivant, par catégorie (EF7).

Toutes les méthodes reçoivent une matrice « historique » : une ligne par
(utilisateur, catégorie), une colonne par mois (chaîne AAAA-MM), valeur = total
des débits du mois. Elles ne voient que les mois strictement antérieurs au mois
prévu : c'est l'appelant qui coupe l'historique (pas de fuite du futur).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

# Mois qui contiennent une grande fête (calendrier_evenements.csv) : les dépenses
# FAMILLE, HABILL et ALIM y sont gonflées et ne représentent pas un mois ordinaire.
CATEGORIES_FESTIVES = ("FAMILLE", "HABILL", "ALIM")


def naive_last(hist: pd.DataFrame) -> pd.Series:
    """M1 — le mois prochain ressemble au dernier mois."""
    return hist.iloc[:, -1]


def mean_last(hist: pd.DataFrame, k: int = 3) -> pd.Series:
    """M2 — moyenne des k derniers mois."""
    return hist.iloc[:, -k:].mean(axis=1)


def median_last(hist: pd.DataFrame, k: int = 6) -> pd.Series:
    """M3 — médiane des k derniers mois : insensible à un mois exceptionnel."""
    return hist.iloc[:, -k:].median(axis=1)


def seasonal_naive(hist: pd.DataFrame, target_month: str) -> pd.Series:
    """M4 — même mois l'année précédente."""
    prev = str(pd.Period(target_month, "M") - 12)
    return hist[prev] if prev in hist.columns else hist.iloc[:, -1]


def robust_median(hist: pd.DataFrame, festive_months: set[str], k: int = 6,
                  shrink: float = 0.85) -> pd.Series:
    """M5 — médiane des k derniers mois ordinaires, légèrement rétrécie.

    - Pour ALIM, FAMILLE et HABILL, les mois de fête sont retirés de la fenêtre.
    - La médiane minimise l'erreur absolue (donc le WAPE) ; un coefficient < 1
      tient compte du grand nombre de couples à dépenses irrégulières, où
      surestimer coûte plus que sous-estimer.
    """
    cats = hist.index.get_level_values("categorie")
    ordinary = [m for m in hist.columns if m not in festive_months]
    result = hist.iloc[:, -k:].median(axis=1)
    festive_rows = np.isin(cats, CATEGORIES_FESTIVES)
    if ordinary:
        result[festive_rows] = hist.loc[festive_rows, ordinary[-k:]].median(axis=1)
    return result * shrink


def monthly_matrix(tx: pd.DataFrame, months: list[str], users: list, categories: list[str]) -> pd.DataFrame:
    """tx : colonnes user_id, categorie, mois, montant_fcfa (débits de dépense seulement)."""
    grouped = tx.groupby(["user_id", "categorie", "mois"]).montant_fcfa.sum()
    full = pd.MultiIndex.from_product([users, categories], names=["user_id", "categorie"])
    matrix = grouped.unstack("mois").reindex(index=full, columns=months).fillna(0.0)
    return matrix


def wape(actual: pd.Series, predicted: pd.Series) -> float:
    denom = actual.abs().sum()
    return float((actual - predicted).abs().sum() / denom) if denom else float("nan")
