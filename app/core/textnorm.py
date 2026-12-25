"""Normalisation des libellés, des sources et des dates.

Ces fonctions servent à la fois au nettoyage du jeu d'entraînement (ml/clean.py),
aux parseurs de relevés (app/core/importers.py) et à la mémoire de corrections.
"""
from __future__ import annotations

import re
import unicodedata
from datetime import datetime

CATEGORIES_DEPENSE = [
    "ALIM", "RESTO", "TRANSP", "LOGEM", "FACTURE", "TELECOM",
    "SANTE", "EDUC", "LOISIR", "HABILL", "FAMILLE", "FRAIS",
]
CATEGORIES = CATEGORIES_DEPENSE + ["EPARGNE", "RETRAIT", "REVENU"]

_SOURCES = {
    "wave": "Wave",
    "orange money": "Orange Money",
    "om": "Orange Money",
    "orange": "Orange Money",
    "banque": "Banque",
    "bank": "Banque",
    "especes": "Espèces",
    "espece": "Espèces",
    "cash": "Espèces",
}


def strip_accents(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def normalize_source(raw: str) -> str:
    """'WAVE ', 'OM', 'especes'... -> nom canonique ; valeur inconnue -> ValueError."""
    key = strip_accents(str(raw)).strip().lower()
    if key not in _SOURCES:
        raise ValueError(f"source inconnue : {raw!r}")
    return _SOURCES[key]


_DATE_FORMATS = (
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%d %H:%M",
    "%Y-%m-%dT%H:%M:%S",
    "%Y-%m-%d",
    "%d/%m/%Y %H:%M:%S",
    "%d/%m/%Y %H:%M",
    "%d/%m/%Y",
)


def parse_datetime(raw: str) -> datetime:
    """Accepte les dates ISO et JJ/MM/AAAA (avec ou sans heure)."""
    value = str(raw).strip()
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(value, fmt)
        except ValueError:
            continue
    raise ValueError(f"date illisible : {raw!r}")


def clean_label(text: str) -> str:
    """Minuscules, sans accents, chiffres masqués : base des variables texte du modèle."""
    text = strip_accents(str(text or "")).lower()
    text = re.sub(r"\d+", " 0 ", text)
    text = re.sub(r"[^a-z0 ]+", " ", text)
    return " ".join(text.split())


# Mots qui décrivent l'opération et non le commerce : retirés pour obtenir la
# « clé commerce » utilisée par la mémoire de corrections.
_OPERATION_WORDS = {
    "achat", "acht", "acaht", "achta", "paiement", "paiemnt", "paiment", "paimeent",
    "paie", "paiem", "pmt", "marchand", "marc", "march", "cb", "carte", "chez",
    "chz", "tpe", "payment", "pay", "facture", "fact", "transfert", "trans", "tran",
    "envoi", "a", "au", "de", "du", "des", "la", "le", "les", "et", "0",
}

# Quartiers et villes qui suivent souvent le nom du commerce
# (« Tangana Sy Pikine ») : ils changent d'une opération à l'autre.
_PLACES = {
    "dakar", "pikine", "guediawaye", "rufisque", "thies", "yoff", "ngor", "ouakam",
    "mermoz", "almadies", "medina", "colobane", "liberte", "keur", "massar",
    "grand", "parcelles", "assainies", "sicap", "plateau", "fann", "hlm", "point",
    "e", "sacre", "coeur", "mbour", "kaolack", "ziguinchor", "saint", "louis",
    "touba", "yeumbeul", "diamniadio", "hann", "maristes", "castors", "baobab",
}


def merchant_key(text: str) -> str:
    """Clé stable d'un commerce : sans casse, accents, chiffres, préfixes ni quartier.

    « PAIEMENT MARCHAND Tangana Sy Pikine 2 » -> « tangana sy »
    """
    tokens = clean_label(text).split()
    tokens = [t for t in tokens if t not in _OPERATION_WORDS]
    while len(tokens) > 1 and tokens[-1] in _PLACES:
        tokens.pop()
    return " ".join(tokens)
