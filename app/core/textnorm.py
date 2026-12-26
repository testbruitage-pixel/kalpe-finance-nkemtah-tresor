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
    value = str(raw).strip()
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(value, fmt)
        except ValueError:
            continue
    raise ValueError(f"date illisible : {raw!r}")


def clean_label(text: str) -> str:
    text = strip_accents(str(text or "")).lower()
    text = re.sub(r"\d+", " 0 ", text)
    text = re.sub(r"[^a-z0 ]+", " ", text)
    return " ".join(text.split())


_OPERATION_WORDS = {
    "achat", "acht", "acaht", "achta", "paiement", "paiemnt", "paiment", "paimeent",
    "paie", "paiem", "pmt", "marchand", "marc", "march", "cb", "carte", "chez",
    "chz", "tpe", "payment", "pay", "facture", "fact", "transfert", "trans", "tran",
    "envoi", "a", "au", "de", "du", "des", "la", "le", "les", "et", "0",
}

_PLACES = {
    "dakar", "pikine", "guediawaye", "rufisque", "thies", "yoff", "ngor", "ouakam",
    "mermoz", "almadies", "medina", "colobane", "liberte", "keur", "massar",
    "grand", "parcelles", "assainies", "sicap", "plateau", "fann", "hlm", "point",
    "e", "sacre", "coeur", "mbour", "kaolack", "ziguinchor", "saint", "louis",
    "touba", "yeumbeul", "diamniadio", "hann", "maristes", "castors", "baobab",
}


_LONG_OPERATION_WORDS = ("paiement", "marchand", "achat", "transfert")


def _strip_glued_prefix(token: str) -> str:
    for word in _LONG_OPERATION_WORDS:
        if token.startswith(word) and len(token) > len(word) + 2:
            return token[len(word):]
    return token


_SPACE_REPAIR_WORDS = _LONG_OPERATION_WORDS + ("chez",)


def _repair_shifted_spaces(tokens: list[str]) -> list[str]:
    out: list[str] = []
    i = 0
    while i < len(tokens):
        token = tokens[i]
        nxt = tokens[i + 1] if i + 1 < len(tokens) else None
        if nxt is not None:
            joined = token + nxt
            for word in _SPACE_REPAIR_WORDS:
                shifted_left = len(token) < len(word) and joined.startswith(word) and len(joined) > len(word)
                shifted_right = (token.startswith(word) and 0 < len(token) - len(word) <= 2)
                if shifted_left or shifted_right:
                    out.append(word)
                    tokens = tokens[:i] + [joined[len(word):]] + tokens[i + 2:]
                    break
            else:
                out.append(token)
                i += 1
                continue
            continue
        out.append(token)
        i += 1
    return out


def _is_misspelled_operation_word(token: str) -> bool:
    if len(token) < 5:
        return False
    return any(_edit_distance(token, word) <= 2 for word in _LONG_OPERATION_WORDS)


def _edit_distance(a: str, b: str) -> int:
    previous = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        current = [i]
        for j, cb in enumerate(b, 1):
            current.append(min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (ca != cb)))
        previous = current
    return previous[-1]


def merchant_key(text: str) -> str:
    tokens = []
    for token in _repair_shifted_spaces(clean_label(text).split()):
        token = _strip_glued_prefix(token)
        if token in _OPERATION_WORDS or _is_misspelled_operation_word(token):
            continue
        tokens.append(token)
    while len(tokens) > 1 and tokens[-1] in _PLACES:
        tokens.pop()
    return " ".join(tokens)
