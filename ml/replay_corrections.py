"""Rejeu chronologique des corrections (section 6.2 du cahier des charges).

Usage : python -m ml.replay_corrections

Les corrections sont rejouées dans l'ordre de date_correction. Avant chaque ligne,
on propose une catégorie avec les seules corrections ANTÉRIEURES du même
utilisateur (aucune fuite du futur), puis la ligne est ajoutée à la mémoire.

Taux d'apprentissage = bonnes propositions / lignes devinables, où une ligne est
devinable si le couple (catégorie initiale, catégorie corrigée) a déjà été vu
pour cet utilisateur. Pour une ligne non devinable, on écrit categorie_initiale.

Produit predictions/corrections_rejeu.csv et docs/resultats/rejeu.json.
"""
from __future__ import annotations

import json
from collections import defaultdict

import pandas as pd

from app.core.learning import CorrectionMemory
from ml.paths import DATA_DIR, PREDICTIONS, REPORTS


def replay(corrections: pd.DataFrame) -> pd.DataFrame:
    df = corrections.sort_values(["date_correction", "transaction_id"], kind="stable").copy()
    memories: dict[str, CorrectionMemory] = defaultdict(CorrectionMemory)
    seen_pairs: set[tuple[str, str, str]] = set()
    proposals, rules, guessable = [], [], []

    for row in df.itertuples(index=False):
        memory = memories[row.user_id]
        pair = (row.user_id, row.categorie_initiale, row.categorie_corrigee)
        is_guessable = pair in seen_pairs

        learned = memory.lookup(row.libelle, row.categorie_initiale)
        if learned is not None:
            proposal, rule = learned.categorie, learned.regle
        else:
            proposal, rule = row.categorie_initiale, "aucune"

        if not is_guessable:
            # consigne : une correction non devinable reçoit sa catégorie initiale
            proposal = row.categorie_initiale
        proposals.append(proposal)
        rules.append(rule)
        guessable.append(is_guessable)

        memory.add(row.libelle, row.categorie_initiale, row.categorie_corrigee)
        seen_pairs.add(pair)

    df["categorie_proposee"] = proposals
    df["regle"] = rules
    df["devinable"] = guessable
    return df


def main() -> None:
    corrections = pd.read_csv(DATA_DIR / "corrections_utilisateurs.csv", dtype=str, keep_default_na=False)
    result = replay(corrections)

    g = result[result.devinable]
    ok = g.categorie_proposee == g.categorie_corrigee
    metrics = {
        "lignes": len(result),
        "devinables": int(len(g)),
        "taux_apprentissage": round(float(ok.mean()), 4),
        "par_regle": {r: {"lignes": int((g.regle == r).sum()),
                          "justes": int(ok[g.regle == r].sum())} for r in ["exacte", "approchee", "aucune"]},
    }
    misses = g[~ok][["user_id", "libelle", "categorie_initiale", "categorie_corrigee", "categorie_proposee", "regle"]]
    metrics["exemples_echecs"] = misses.head(15).to_dict("records")
    (REPORTS / "rejeu.json").write_text(json.dumps(metrics, ensure_ascii=False, indent=2), "utf-8")

    out = corrections[["transaction_id"]].merge(result[["transaction_id", "categorie_proposee"]],
                                                on="transaction_id", how="left")
    assert len(out) == len(corrections) and out.categorie_proposee.ne("").all()
    assert not out.transaction_id.duplicated().any()
    out.to_csv(PREDICTIONS / "corrections_rejeu.csv", index=False, encoding="utf-8")
    print(json.dumps({k: v for k, v in metrics.items() if k != "exemples_echecs"}, indent=2))
    print(misses.head(15).to_string())


if __name__ == "__main__":
    main()
