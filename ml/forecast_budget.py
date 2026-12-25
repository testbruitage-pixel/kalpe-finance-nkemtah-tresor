"""Prévision des dépenses de juillet 2026 (section 6.3).

Usage : python -m ml.forecast_budget

1. Construit la matrice mensuelle (utilisateur × catégorie de dépense × mois)
   à partir du jeu nettoyé : montants x100 corrigés, catégories manquantes ou
   incohérentes remplacées par la prédiction du modèle quand elle existe.
2. Compare les méthodes sur trois mois passés (avril, mai, juin 2026) : pour
   prévoir le mois M, chaque méthode ne voit que les mois < M.
3. Applique la meilleure méthode à juillet 2026 -> predictions/budget_juillet_2026.csv
"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor

from app.core.forecast import (
    mean_last, median_last, monthly_matrix, naive_last, robust_median, seasonal_naive, wape,
)
from app.core.textnorm import CATEGORIES_DEPENSE
from ml.paths import DATA_DIR, PROCESSED, PREDICTIONS, REPORTS, SEED

BACKTEST_MONTHS = ["2026-04", "2026-05", "2026-06"]
TARGET_MONTH = "2026-07"


def load_history() -> pd.DataFrame:
    full = PROCESSED / "train_categories_full.pkl"
    df = pd.read_pickle(full if full.exists() else PROCESSED / "train_clean.pkl")
    if "categorie_finale" not in df.columns:
        df["categorie_finale"] = df.categorie.where(df.train_ok, "")
    df = df[(df.sens == "debit") & df.categorie_finale.isin(CATEGORIES_DEPENSE)]
    return df.rename(columns={"categorie": "categorie_etiquette", "categorie_finale": "categorie"})


def festive_months() -> set[str]:
    cal = pd.read_csv(DATA_DIR / "calendrier_evenements.csv", parse_dates=["date"])
    big = cal[~cal.evenement.str.contains("Rentrée|Début du Ramadan")]
    return set(big.date.dt.to_period("M").astype(str))


# --------------------------------------------------------------------------- modèle appris

def lag_features(matrix: pd.DataFrame, target: str, festive: set[str]) -> pd.DataFrame:
    cols = [c for c in matrix.columns if c < target]
    h = matrix[cols]
    feats = pd.DataFrame(index=matrix.index)
    for lag in range(1, 7):
        feats[f"lag{lag}"] = h.iloc[:, -lag]
    feats["med3"] = h.iloc[:, -3:].median(axis=1)
    feats["med6"] = h.iloc[:, -6:].median(axis=1)
    feats["mean12"] = h.iloc[:, -12:].mean(axis=1)
    feats["nonzero6"] = (h.iloc[:, -6:] > 0).sum(axis=1)
    prev_year = str(pd.Period(target, "M") - 12)
    feats["same_month_ly"] = h[prev_year] if prev_year in h.columns else np.nan
    feats["fete_mois_cible"] = int(target in festive)
    feats["fete_mois_precedent"] = int(str(pd.Period(target, "M") - 1) in festive)
    feats["categorie"] = pd.Categorical(matrix.index.get_level_values("categorie"),
                                        categories=CATEGORIES_DEPENSE).codes
    return feats


def gbm_forecast(matrix: pd.DataFrame, target: str, festive: set[str], n_train_months: int = 9) -> pd.Series:
    """M6 — gradient boosting (perte absolue) sur des variables de retard.

    Entraîné sur les n mois précédant `target`, chacun prédit avec ses propres
    retards : aucune donnée postérieure au mois `target - 1` n'est utilisée.
    """
    target_p = pd.Period(target, "M")
    X_parts, y_parts = [], []
    for offset in range(1, n_train_months + 1):
        month = str(target_p - offset)
        if month not in matrix.columns or sum(c < month for c in matrix.columns) < 6:
            continue
        X_parts.append(lag_features(matrix, month, festive))
        y_parts.append(matrix[month])
    model = HistGradientBoostingRegressor(loss="absolute_error", max_iter=300, learning_rate=0.05,
                                          max_leaf_nodes=31, min_samples_leaf=50,
                                          categorical_features=["categorie"], random_state=SEED)
    model.fit(pd.concat(X_parts), pd.concat(y_parts))
    pred = model.predict(lag_features(matrix, target, festive))
    return pd.Series(np.clip(pred, 0, None), index=matrix.index)


# --------------------------------------------------------------------------- comparaison

def methods(festive: set[str]):
    return {
        "M1_dernier_mois": lambda h, t: naive_last(h),
        "M2_moyenne_3_mois": lambda h, t: mean_last(h, 3),
        "M3_mediane_6_mois": lambda h, t: median_last(h, 6),
        "M4_meme_mois_annee_precedente": lambda h, t: seasonal_naive(h, t),
        "M5_mediane_robuste_fetes": lambda h, t: robust_median(h, festive, 6, 0.85),
    }


def backtest(matrix: pd.DataFrame, festive: set[str]) -> pd.DataFrame:
    rows = []
    for target in BACKTEST_MONTHS:
        hist = matrix[[c for c in matrix.columns if c < target]]
        actual = matrix[target]
        for name, fn in methods(festive).items():
            rows.append({"methode": name, "mois": target, "wape": wape(actual, fn(hist, target))})
        rows.append({"methode": "M6_gradient_boosting", "mois": target,
                     "wape": wape(actual, gbm_forecast(matrix[[c for c in matrix.columns if c <= target]],
                                                       target, festive))})
    return pd.DataFrame(rows)


def main() -> None:
    tx = load_history()
    users = sorted(pd.read_csv(DATA_DIR / "transactions_train.csv", usecols=["user_id"]).user_id.unique())
    months = [str(p) for p in pd.period_range("2024-07", "2026-06", freq="M")]
    festive = festive_months()

    matrix = monthly_matrix(tx, months, users, CATEGORIES_DEPENSE)
    raw = matrix  # montants déjà corrigés des x100
    res = backtest(matrix, festive)
    table = res.pivot(index="methode", columns="mois", values="wape")
    table["moyenne"] = table.mean(axis=1)
    table = table.sort_values("moyenne")
    print(table.round(4).to_string())

    # Effet des montants aberrants : même comparaison sans la correction x100.
    tx_raw = tx.assign(montant_fcfa=tx.montant_brut)
    matrix_raw = monthly_matrix(tx_raw, months, users, CATEGORIES_DEPENSE)
    res_raw = backtest(matrix_raw, festive).groupby("methode").wape.mean()

    best = table.index[0]
    matrix_with_target = matrix.copy()
    if best == "M6_gradient_boosting":
        matrix_with_target[TARGET_MONTH] = 0.0
        pred = gbm_forecast(matrix_with_target, TARGET_MONTH, festive)
    else:
        pred = methods(festive)[best](matrix, TARGET_MONTH)

    out = pred.round().astype("int64").rename("montant_prevu").reset_index()
    template = pd.read_csv(DATA_DIR / "modele_soumission_budget.csv")[["user_id", "categorie"]]
    out = template.merge(out, on=["user_id", "categorie"], how="left")
    assert len(out) == 6240 and out.montant_prevu.notna().all()
    assert not out.duplicated(["user_id", "categorie"]).any()
    out.to_csv(PREDICTIONS / "budget_juillet_2026.csv", index=False, encoding="utf-8")

    report = {
        "backtest": table.round(4).reset_index().to_dict("records"),
        "backtest_sans_correction_x100": res_raw.round(4).to_dict(),
        "methode_retenue": best,
        "total_prevu_juillet": int(out.montant_prevu.sum()),
    }
    (REPORTS / "prevision.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), "utf-8")
    print("retenue :", best)
    print("sans correction x100 :", res_raw.round(4).to_dict())


if __name__ == "__main__":
    main()
