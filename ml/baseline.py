"""Baseline par règles de mots-clés (section 6.1), écrite à la main avant tout modèle.

Ordre : sens et type d'opération d'abord (règles sûres), puis mots-clés du
libellé, puis une catégorie par défaut selon le type d'opération.
"""
from __future__ import annotations

import pandas as pd

from app.core.textnorm import clean_label

KEYWORDS: list[tuple[str, tuple[str, ...]]] = [
    ("EPARGNE", ("tontine", "epargne", "cotisation", "caisse", "natt", "mutuelle epargne")),
    ("LOGEM", ("loyer", "caution", "bail", "chambre", "appart", "location", "syndic", "bailleur")),
    ("FACTURE", ("senelec", "woyofal", "sen eau", "seneau", "eau", "electricite", "compteur", "kwh")),
    ("TELECOM", ("pass", "internet", "credit", "fibre", "orange", "free", "expresso", "recharge", "forfait", "go")),
    ("SANTE", ("pharmacie", "clinique", "hopital", "medecin", "consultation", "analyse", "dentiste", "sante",
               "ordonnance", "ipm")),
    ("EDUC", ("ecole", "scolarite", "inscription", "universite", "formation", "cours", "fournitures",
              "librairie", "college", "lycee", "frais scolaires")),
    ("TRANSP", ("taxi", "yango", "heetch", "vtc", "carburant", "station", "essence", "bus", "ddd", "tata",
                "brt", "ter", "clando", "moto", "garage", "covoiturage", "billet", "peage", "transport")),
    ("RESTO", ("restaurant", "resto", "fast food", "dibi", "dibiterie", "tangana", "cafe", "pizzeria",
               "pizza", "shawarma", "dejeuner", "diner", "glacier", "snack", "grillade")),
    ("ALIM", ("superette", "supermarche", "auchan", "marche", "boulangerie", "boucherie", "alimentation",
              "epicerie", "legumes", "poisson", "riz", "popote", "mini market", "boutique", "ndogou", "depense")),
    ("LOISIR", ("streaming", "netflix", "canal", "cinema", "plage", "match", "jeu", "concert", "abonnement",
                "spotify", "sortie", "salle de sport", "gym")),
    ("HABILL", ("tissus", "tailleur", "couture", "pret a porter", "chaussures", "coiffure", "tresses",
                "salon", "cosmetiques", "beaute", "habits", "vetements", "boutique mode", "meches")),
    ("FAMILLE", ("bapteme", "mariage", "deuil", "aide", "famille", "maman", "papa", "petit frere",
                 "soeur", "tabaski", "korite", "ceremonie", "sadaka", "ndeye")),
]

DEFAULT_BY_TYPE = {
    "achat_credit": "TELECOM", "frais": "FRAIS", "retrait": "RETRAIT", "paiement_facture": "FACTURE",
    "virement_emis": "EPARGNE", "transfert_envoye": "FAMILLE", "paiement_marchand": "ALIM",
}


def predict_row(libelle: str, type_operation: str, sens: str) -> str:
    if sens == "credit":
        return "REVENU"
    if type_operation in {"achat_credit", "frais", "retrait", "paiement_facture"}:
        return DEFAULT_BY_TYPE[type_operation]
    text = f" {clean_label(libelle)} "
    for category, words in KEYWORDS:
        if any(f" {w} " in text for w in words):
            return category
    return DEFAULT_BY_TYPE.get(type_operation, "ALIM")


def predict(df: pd.DataFrame) -> pd.Series:
    return pd.Series([predict_row(l, t, s) for l, t, s in zip(df.libelle, df.type_operation, df.sens)],
                     index=df.index)
