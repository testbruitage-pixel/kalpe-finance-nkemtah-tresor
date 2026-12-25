"""Audit chiffré et nettoyage de transactions_train.csv.

Usage : python -m ml.clean

Produit :
- data/processed/train_clean.pkl  (jeu nettoyé, hors dépôt)
- docs/resultats/audit.json       (compteurs de chaque anomalie)
- docs/resultats/audit.md         (tableau anomalie / nombre / traitement)

Chaque anomalie reçoit l'une des trois décisions demandées : corriger, exclure, conserver.
La détection des étiquettes bruitées par validation croisée est faite dans
ml/train_categorizer.py, car elle a besoin du modèle.
"""
from __future__ import annotations

import json

import pandas as pd

from app.core.textnorm import CATEGORIES, normalize_source, parse_datetime
from ml.paths import DATA_DIR, PROCESSED, REPORTS

# Un montant au moins 20 fois supérieur à la médiane de son couple
# (type d'opération, catégorie) et multiple de 100 est traité comme une saisie x100.
OUTLIER_RATIO = 20

TYPES_CREDIT = {"transfert_recu", "virement_recu"}


def load_raw() -> pd.DataFrame:
    return pd.read_csv(DATA_DIR / "transactions_train.csv", dtype=str, keep_default_na=False)


def audit_and_clean(raw: pd.DataFrame) -> tuple[pd.DataFrame, list[dict]]:
    rows: list[dict] = []

    def log(code, anomalie, nombre, decision, justification):
        rows.append({"code": code, "anomalie": anomalie, "nombre": int(nombre),
                     "decision": decision, "justification": justification})

    df = raw.copy()
    n_raw = len(df)

    # A1 — doublons exacts (même identifiant et mêmes valeurs)
    dup = df.duplicated(keep="first")
    log("A1", "Lignes en double (identifiant et contenu identiques)", dup.sum(), "exclure",
        "Une même opération comptée deux fois fausserait l'entraînement et doublerait les dépenses.")
    df = df[~dup].copy()
    assert not df.transaction_id.duplicated().any(), "identifiant en double au contenu différent"

    # A2 — dates au format JJ/MM/AAAA HH:MM
    slash = df.date_heure.str.contains("/")
    log("A2", "Dates au format JJ/MM/AAAA HH:MM au lieu de l'ISO", slash.sum(), "corriger",
        "La date reste lisible sans ambiguïté (jour en premier) ; seules les secondes manquent.")
    df["date_heure"] = df.date_heure.map(parse_datetime)

    # A3 — sources écrites de plusieurs façons
    canon = {"Wave", "Orange Money", "Banque", "Espèces"}
    bad_source = ~df.source.isin(canon)
    log("A3", "Source mal orthographiée ('WAVE ', 'OM', 'banque', 'especes')", bad_source.sum(),
        "corriger", "Même canal sous une autre graphie : on ramène aux 4 valeurs du README.")
    df["source"] = df.source.map(normalize_source)

    # A4 — montants négatifs alors que le sens est déjà porté par la colonne sens
    amount = pd.to_numeric(df.montant_fcfa, errors="raise")
    neg = amount < 0
    log("A4", "Montant négatif (le sens est déjà donné par la colonne sens)", neg.sum(), "corriger",
        "Toutes ces lignes sont des débits : on garde la valeur absolue.")
    df["montant_fcfa"] = amount.abs().astype("int64")

    # A5 — libellé vide
    empty_label = df.libelle.str.strip() == ""
    log("A5", "Libellé vide", empty_label.sum(), "conserver",
        "Le type d'opération, le montant et la source suffisent souvent ; "
        "le modèle doit savoir traiter ce cas, qui peut arriver à l'import.")

    # A6 — catégorie manquante
    missing = df.categorie == ""
    log("A6", "Catégorie manquante", missing.sum(), "exclure (entraînement)",
        "Sans étiquette, la ligne ne sert pas à l'apprentissage ; elle reste dans l'historique "
        "de prévision avec la catégorie prédite par le modèle.")

    # A7 — crédit étiqueté comme une dépense
    spend_credit = (df.sens == "credit") & ~df.categorie.isin(["REVENU", ""])
    log("A7", "Crédit (argent reçu) étiqueté comme une dépense", spend_credit.sum(), "corriger",
        "Toutes les opérations reçues du jeu sont des revenus (salaire, paiement client, dépôt) : "
        "on les réétiquette REVENU.")
    df.loc[spend_credit, "categorie"] = "REVENU"

    # A8 — étiquette incompatible avec le type d'opération
    expected = {"achat_credit": {"TELECOM"}, "frais": {"FRAIS"}, "retrait": {"RETRAIT"},
                "paiement_facture": {"FACTURE"}}
    incompatible = pd.Series(False, index=df.index)
    for op, allowed in expected.items():
        incompatible |= (df.type_operation == op) & ~df.categorie.isin(allowed | {""})
    log("A8", "Étiquette incohérente avec le type (ex. achat de crédit classé SANTE)",
        incompatible.sum(), "exclure (entraînement)",
        "Bruit d'étiquetage réparti uniformément entre les catégories : appris tel quel, "
        "il dégrade le modèle. Ces lignes gardent la catégorie prédite pour la prévision.")

    # A9 — montants aberrants (saisie x100)
    med = df.groupby(["type_operation", "categorie"]).montant_fcfa.transform("median")
    outlier = (df.montant_fcfa > OUTLIER_RATIO * med) & (df.montant_fcfa % 100 == 0)
    log("A9", f"Montant aberrant : plus de {OUTLIER_RATIO} fois la médiane du couple "
              "(type, catégorie) et multiple de 100", outlier.sum(), "corriger (÷100)",
        "Ex. facture SEN'EAU de 740 000 F pour une médiane de 6 600 F : un facteur 100 "
        "(deux zéros de trop) explique la quasi-totalité des cas. Le montant d'origine est conservé "
        "dans montant_brut.")
    df["montant_brut"] = df.montant_fcfa
    df.loc[outlier, "montant_fcfa"] = df.loc[outlier, "montant_fcfa"] // 100

    # A10 — catégorie hors référentiel
    unknown = ~df.categorie.isin(CATEGORIES + [""])
    log("A10", "Code catégorie hors des 15 codes de categories.csv", unknown.sum(), "exclure",
        "Aucun cas trouvé : le contrôle reste dans le pipeline.")

    df["flag_doublon"] = False
    df["flag_libelle_vide"] = empty_label
    df["flag_cat_manquante"] = missing
    df["flag_credit_corrige"] = spend_credit
    df["flag_incoherent"] = incompatible
    df["flag_aberrant"] = outlier
    df["train_ok"] = ~(missing | incompatible | unknown)
    df["mois"] = df.date_heure.dt.to_period("M").astype(str)

    summary = {"lignes_brutes": n_raw, "lignes_apres_dedoublonnage": len(df),
               "lignes_utilisables_entrainement": int(df.train_ok.sum())}
    rows.append({"code": "BILAN", **summary})
    return df, rows


def write_reports(rows: list[dict]) -> None:
    (REPORTS / "audit.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2), "utf-8")
    lines = ["| Code | Anomalie | Nombre | Décision | Justification |", "|---|---|---:|---|---|"]
    for r in rows:
        if r["code"] == "BILAN":
            continue
        lines.append(f"| {r['code']} | {r['anomalie']} | {fmt(r['nombre'])} | {r['decision']} | "
                     f"{r['justification']} |")
    bilan = rows[-1]
    lines.append("")
    lines.append(f"Lignes brutes : {fmt(bilan['lignes_brutes'])} — après dédoublonnage : "
                 f"{fmt(bilan['lignes_apres_dedoublonnage'])} — utilisables pour l'entraînement : "
                 f"{fmt(bilan['lignes_utilisables_entrainement'])}")
    (REPORTS / "audit.md").write_text("\n".join(lines) + "\n", "utf-8")


def fmt(n: int) -> str:
    return f"{n:,}".replace(",", " ")


def main() -> None:
    raw = load_raw()
    df, rows = audit_and_clean(raw)
    df.to_pickle(PROCESSED / "train_clean.pkl")
    write_reports(rows)
    for r in rows:
        print(r)


if __name__ == "__main__":
    main()

