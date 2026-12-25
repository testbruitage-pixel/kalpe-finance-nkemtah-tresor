"""Entraînement et évaluation du modèle de catégorisation (section 6.1).

Usage : python -m ml.train_categorizer        (≈ 20 min sur un portable)

1. Baseline par mots-clés (ml/baseline.py).
2. Modèle appris : TF-IDF mots + caractères + variables (type, sens, source,
   tranche de montant, heure) -> SGDClassifier (perte modified_huber, qui donne
   des probabilités utilisées comme score de confiance).
3. Validation croisée GroupKFold à 5 plis PAR UTILISATEUR : le test porte sur
   80 utilisateurs jamais vus, la validation doit l'imiter.
4. Détection des étiquettes bruitées restantes (A11) : prédiction hors pli très
   confiante et contraire à l'étiquette. Elles sont exclues de l'ajustement final.
5. Modèle final sur tout le train + modèle auxiliaire du type d'opération
   (absent des relevés Wave et banque), sauvegardés dans models/categorizer.joblib.
6. Prédictions du test -> predictions/categories_test.csv.
"""
from __future__ import annotations

import json
import time

import joblib
import matplotlib
import numpy as np
import pandas as pd
from sklearn.linear_model import SGDClassifier
from sklearn.metrics import accuracy_score, classification_report, confusion_matrix, f1_score
from sklearn.model_selection import GroupKFold
from sklearn.pipeline import make_pipeline
from sklearn.feature_extraction.text import TfidfVectorizer

from app.core.features import build_frame, build_vectorizer
from app.core.textnorm import CATEGORIES, clean_label, normalize_source, parse_datetime
from ml import baseline
from ml.paths import DATA_DIR, MODELS, PREDICTIONS, PROCESSED, REPORTS, SEED

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

N_FOLDS = 5
NOISE_CONFIDENCE = 0.90


def make_classifier() -> SGDClassifier:
    return SGDClassifier(loss="modified_huber", alpha=1e-5, max_iter=50, tol=1e-4,
                         random_state=SEED, n_jobs=-1)


def type_text(df: pd.DataFrame) -> pd.Series:
    return (df.libelle.fillna("").map(clean_label) + " sens_" + df.sens
            + " src_" + df.source.str.replace(" ", "_"))


def log(msg: str, t0=[time.time()]) -> None:  # noqa: B006 (chronomètre partagé volontaire)
    print(f"[{time.time() - t0[0]:7.1f}s] {msg}", flush=True)


def plot_confusion(cm: np.ndarray, labels: list[str], path) -> None:
    norm = cm / cm.sum(axis=1, keepdims=True)
    fig, ax = plt.subplots(figsize=(9, 7.5))
    im = ax.imshow(norm, cmap="Greens", vmin=0, vmax=1)
    ax.set_xticks(range(len(labels)), labels, rotation=60, ha="right", fontsize=8)
    ax.set_yticks(range(len(labels)), labels, fontsize=8)
    for i in range(len(labels)):
        for j in range(len(labels)):
            if norm[i, j] >= 0.01:
                ax.text(j, i, f"{norm[i, j]:.2f}", ha="center", va="center", fontsize=6.5,
                        color="white" if norm[i, j] > 0.5 else "black")
    ax.set_xlabel("Catégorie prédite")
    ax.set_ylabel("Catégorie de référence")
    ax.set_title("Matrice de confusion (validation GroupKFold, normalisée par ligne)")
    fig.colorbar(im, fraction=0.04)
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


def main() -> None:
    df = pd.read_pickle(PROCESSED / "train_clean.pkl")
    data = df[df.train_ok].reset_index(drop=True)
    y, groups = data.categorie.values, data.user_id.values
    log(f"{len(data)} lignes étiquetées, {data.user_id.nunique()} utilisateurs")

    # 1. Baseline
    base_pred = baseline.predict(data)
    base_f1 = f1_score(y, base_pred, average="macro")
    log(f"baseline mots-clés : F1 macro = {base_f1:.4f}")

    # 2-3. Validation croisée par utilisateur
    X = build_frame(data)
    oof_pred = np.empty(len(data), dtype=object)
    oof_conf = np.zeros(len(data))
    oof_label_proba = np.zeros(len(data))
    fold_scores = []
    for fold, (tr, va) in enumerate(GroupKFold(n_splits=N_FOLDS).split(X, y, groups)):
        model = make_pipeline(build_vectorizer(), make_classifier())
        model.fit(X.iloc[tr], y[tr])
        proba = model.predict_proba(X.iloc[va])
        classes = model.classes_
        oof_pred[va] = classes[proba.argmax(1)]
        oof_conf[va] = proba.max(1)
        idx = pd.Index(classes).get_indexer(y[va])
        oof_label_proba[va] = proba[np.arange(len(va)), idx]
        fold_scores.append(f1_score(y[va], oof_pred[va], average="macro"))
        log(f"pli {fold + 1}/{N_FOLDS} : F1 macro = {fold_scores[-1]:.4f}")

    model_f1 = f1_score(y, oof_pred, average="macro")
    log(f"modèle : F1 macro hors pli = {model_f1:.4f} (± {np.std(fold_scores):.4f})")

    labels = [c for c in CATEGORIES if c in set(y)]
    cm = confusion_matrix(y, oof_pred, labels=labels)
    pd.DataFrame(cm, index=labels, columns=labels).to_csv(REPORTS / "matrice_confusion.csv")
    plot_confusion(cm, labels, REPORTS / "matrice_confusion.png")
    report = classification_report(y, oof_pred, labels=labels, output_dict=True, zero_division=0)
    base_report = classification_report(y, base_pred, labels=labels, output_dict=True, zero_division=0)

    # Erreurs à analyser : on garde le contexte utile.
    errors = data.assign(prediction=oof_pred, confiance=oof_conf.round(3))[oof_pred != y]
    errors[["transaction_id", "user_id", "source", "type_operation", "libelle", "montant_fcfa", "categorie",
            "prediction", "confiance"]].to_csv(REPORTS / "erreurs_validation.csv", index=False)

    # 4. Bruit d'étiquetage résiduel (A11)
    noisy = (oof_pred != y) & (oof_conf >= NOISE_CONFIDENCE) & (oof_label_proba <= 0.02)
    log(f"étiquettes suspectes (A11) : {noisy.sum()}")

    # 5. Ajustement final
    final_rows = ~noisy
    model = make_pipeline(build_vectorizer(), make_classifier())
    model.fit(X[final_rows], y[final_rows])
    vectorizer, clf = model.steps[0][1], model.steps[1][1]

    type_data = df.reset_index(drop=True)
    type_model = make_pipeline(TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 4), min_df=3, sublinear_tf=True),
                               SGDClassifier(loss="modified_huber", alpha=1e-5, random_state=SEED, n_jobs=-1))
    tt = type_text(type_data)
    tgk = GroupKFold(n_splits=3)
    tr, va = next(tgk.split(tt, type_data.type_operation, type_data.user_id))
    type_model.fit(tt.iloc[tr], type_data.type_operation.iloc[tr])
    type_acc = accuracy_score(type_data.type_operation.iloc[va], type_model.predict(tt.iloc[va]))
    type_model.fit(tt, type_data.type_operation)
    log(f"modèle du type d'opération : exactitude = {type_acc:.4f}")

    bundle = {"vectorizer": vectorizer, "clf": clf,
              "type_vectorizer": type_model.steps[0][1], "type_clf": type_model.steps[1][1],
              "version": time.strftime("%Y-%m-%d"), "f1_validation": round(model_f1, 4)}
    joblib.dump(bundle, MODELS / "categorizer.joblib", compress=3)

    # 6. Prédictions du test
    test = pd.read_csv(DATA_DIR / "transactions_test.csv", dtype=str, keep_default_na=False)
    test["date_heure"] = test.date_heure.map(parse_datetime)
    test["source"] = test.source.map(normalize_source)
    test["montant_fcfa"] = pd.to_numeric(test.montant_fcfa).abs()
    test_pred = clf.predict(vectorizer.transform(build_frame(test)))
    sub = pd.DataFrame({"transaction_id": test.transaction_id, "categorie_predite": test_pred})
    template = pd.read_csv(DATA_DIR / "modele_soumission_categories.csv", dtype=str)[["transaction_id"]]
    sub = template.merge(sub, on="transaction_id", how="left")
    assert len(sub) == 64465 and sub.categorie_predite.notna().all() and not sub.transaction_id.duplicated().any()
    sub.to_csv(PREDICTIONS / "categories_test.csv", index=False, encoding="utf-8")
    log(f"categories_test.csv écrit ({len(sub)} lignes)")

    # Catégorie finale du train pour la prévision : étiquette si fiable, sinon prédiction.
    full = df.copy()
    full_pred = clf.predict(vectorizer.transform(build_frame(full)))
    noisy_ids = set(data.transaction_id[noisy])
    reliable = full.train_ok & ~full.transaction_id.isin(noisy_ids)
    full["categorie_finale"] = np.where(reliable, full.categorie, full_pred)
    full.to_pickle(PROCESSED / "train_categories_full.pkl")

    metrics = {
        "baseline_f1_macro": round(base_f1, 4),
        "modele_f1_macro": round(model_f1, 4),
        "modele_f1_par_pli": [round(s, 4) for s in fold_scores],
        "modele_exactitude": round(accuracy_score(y, oof_pred), 4),
        "baseline_exactitude": round(accuracy_score(y, base_pred), 4),
        "f1_par_categorie": {c: {"modele": round(report[c]["f1-score"], 4),
                                 "baseline": round(base_report[c]["f1-score"], 4),
                                 "support": int(report[c]["support"])} for c in labels},
        "etiquettes_suspectes_A11": int(noisy.sum()),
        "type_operation_exactitude": round(type_acc, 4),
        "distribution_test": sub.categorie_predite.value_counts().to_dict(),
    }
    (REPORTS / "categorisation.json").write_text(json.dumps(metrics, ensure_ascii=False, indent=2), "utf-8")
    log("terminé")


if __name__ == "__main__":
    main()
