"""Lecture des trois formats de relevés simulés (EF3) et empreinte anti-doublon (EF4).

Chaque parseur renvoie un ImportResult : les lignes valides, prêtes à catégoriser,
et les lignes rejetées avec leur numéro et leur motif. Aucune retouche manuelle
des fichiers de exports_bruts/ n'est nécessaire.

| Format        | Séparateur | Encodage    | Date               | Montant                     |
|---------------|------------|-------------|--------------------|-----------------------------|
| Wave          | ,          | UTF-8       | ISO 8601 (…Z)      | signé, entier               |
| Orange Money  | ;          | cp1252      | JJ/MM/AAAA HH:MM   | « 5 000 FCFA » + Débit/Crédit|
| Banque        | ;          | UTF-8 + BOM | JJ/MM/AAAA         | Débit / Crédit, virgule déc.|
"""
from __future__ import annotations

import csv
import hashlib
import io
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime

from app.core.textnorm import clean_label, parse_datetime, strip_accents

TYPES_OPERATION = {
    "paiement_marchand", "transfert_envoye", "transfert_recu", "virement_emis",
    "virement_recu", "paiement_facture", "achat_credit", "retrait", "frais",
}


@dataclass
class ParsedRow:
    date_heure: datetime
    libelle: str
    montant_fcfa: int
    sens: str                      # "debit" ou "credit"
    source: str                    # Wave, Orange Money, Banque
    type_operation: str | None     # connu pour Orange Money, déduit sinon
    reference: str | None          # identifiant externe s'il existe
    ligne: int                     # numéro de ligne dans le fichier (1 = première ligne)
    empreinte: str = ""


@dataclass
class Rejet:
    ligne: int
    contenu: str
    motif: str


@dataclass
class ImportResult:
    format: str
    lignes: list[ParsedRow] = field(default_factory=list)
    rejets: list[Rejet] = field(default_factory=list)


class FormatInconnu(ValueError):
    pass


# --------------------------------------------------------------------------- outils

def decode(data: bytes) -> str:
    """UTF-8 (avec ou sans BOM) sinon cp1252, l'encodage des exports Orange Money."""
    if data.startswith(b"\xef\xbb\xbf"):
        return data[3:].decode("utf-8")
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode("cp1252")


def parse_amount(raw: str) -> float:
    """'5 000 FCFA', '22 500,00', '-6000', '1 200' -> nombre (signe conservé)."""
    text = str(raw).replace("FCFA", "").replace("XOF", "")
    text = re.sub(r"[\s  ]", "", text)
    if text.count(",") == 1 and "." not in text:
        text = text.replace(",", ".")
    if not re.fullmatch(r"[+-]?\d+(\.\d+)?", text):
        raise ValueError(f"montant illisible : {raw!r}")
    return float(text)


def to_fcfa(value: float) -> int:
    if value != int(value):
        # le franc CFA n'a pas de centimes : une valeur décimale signale une erreur de saisie
        raise ValueError(f"montant avec centimes : {value}")
    return int(abs(value))


def fingerprint(user_id: int, row: ParsedRow, occurrence: int) -> str:
    """Empreinte stable d'une opération pour un utilisateur.

    Avec une référence externe (Wave, Orange Money) : source + référence.
    Sans référence (banque) : date, montant, sens, libellé normalisé et rang
    d'occurrence, pour garder deux achats identiques le même jour.
    """
    if row.reference:
        key = f"{user_id}|{row.source}|{row.reference}"
    else:
        key = (f"{user_id}|{row.source}|{row.date_heure:%Y-%m-%d}|{row.montant_fcfa}|"
               f"{row.sens}|{clean_label(row.libelle)}|{occurrence}")
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


def assign_fingerprints(user_id: int, rows: list[ParsedRow]) -> None:
    seen: Counter[tuple] = Counter()
    for row in rows:
        base = (row.source, row.date_heure.date(), row.montant_fcfa, row.sens,
                clean_label(row.libelle))
        seen[base] += 1
        row.empreinte = fingerprint(user_id, row, seen[base])


# --------------------------------------------------------------------------- parseurs

def detect_format(text: str) -> str:
    head = strip_accents(text[:400]).lower()
    first = head.splitlines()[0] if head else ""
    if first.startswith("transaction id,timestamp"):
        return "wave"
    if first.startswith("reference;date;operation"):
        return "orange_money"
    if first.startswith("releve de compte"):
        return "banque"
    raise FormatInconnu("format de relevé non reconnu (Wave, Orange Money ou banque attendus)")


def parse_wave(text: str) -> ImportResult:
    result = ImportResult("wave")
    reader = csv.reader(io.StringIO(text), delimiter=",")
    header = next(reader, None)
    for num, cells in enumerate(reader, start=2):
        if not any(c.strip() for c in cells):
            continue
        try:
            if len(cells) != 5:
                raise ValueError(f"{len(cells)} colonnes au lieu de 5")
            ref, stamp, label, amount, currency = (c.strip() for c in cells)
            if currency.upper() != "XOF":
                raise ValueError(f"devise {currency!r} non gérée")
            if not ref:
                raise ValueError("identifiant de transaction manquant")
            value = parse_amount(amount)
            if value == 0:
                raise ValueError("montant nul")
            when = parse_datetime(stamp.rstrip("Z").replace("T", " "))
            result.lignes.append(ParsedRow(
                date_heure=when, libelle=label, montant_fcfa=to_fcfa(value),
                sens="debit" if value < 0 else "credit", source="Wave",
                type_operation=None, reference=ref, ligne=num))
        except ValueError as exc:
            result.rejets.append(Rejet(num, ",".join(cells), str(exc)))
    if header is None:
        result.rejets.append(Rejet(1, "", "fichier vide"))
    return result


def parse_orange_money(text: str) -> ImportResult:
    result = ImportResult("orange_money")
    reader = csv.reader(io.StringIO(text), delimiter=";")
    next(reader, None)
    for num, cells in enumerate(reader, start=2):
        if not any(c.strip() for c in cells):
            continue
        try:
            if len(cells) != 6:
                raise ValueError(f"{len(cells)} colonnes au lieu de 6")
            ref, stamp, op, label, sens, amount = (c.strip() for c in cells)
            if not ref:
                raise ValueError("référence manquante")
            sens_key = strip_accents(sens).lower()
            if sens_key not in {"debit", "credit"}:
                raise ValueError(f"sens {sens!r} inconnu")
            op = op.lower()
            if op not in TYPES_OPERATION:
                raise ValueError(f"type d'opération {op!r} inconnu")
            value = parse_amount(amount)
            if value <= 0:
                raise ValueError("montant nul ou négatif")
            result.lignes.append(ParsedRow(
                date_heure=parse_datetime(stamp), libelle=label, montant_fcfa=to_fcfa(value),
                sens=sens_key, source="Orange Money", type_operation=op,
                reference=ref, ligne=num))
        except ValueError as exc:
            result.rejets.append(Rejet(num, ";".join(cells), str(exc)))
    return result


def parse_banque(text: str) -> ImportResult:
    """Trois lignes d'en-tête (titre, période, vide) puis les colonnes."""
    result = ImportResult("banque")
    lines = text.splitlines()
    start = next((i for i, l in enumerate(lines)
                  if strip_accents(l).lower().startswith("date operation")), None)
    if start is None:
        result.rejets.append(Rejet(1, lines[0] if lines else "", "ligne des colonnes introuvable"))
        return result
    reader = csv.reader(io.StringIO("\n".join(lines[start + 1:])), delimiter=";")
    for offset, cells in enumerate(reader):
        num = start + 2 + offset
        if not any(c.strip() for c in cells):
            continue
        try:
            if len(cells) != 4:
                raise ValueError(f"{len(cells)} colonnes au lieu de 4")
            stamp, label, debit, credit = (c.strip() for c in cells)
            if bool(debit) == bool(credit):
                raise ValueError("il faut exactement un montant, au débit ou au crédit")
            value = parse_amount(debit or credit)
            if value <= 0:
                raise ValueError("montant nul ou négatif")
            # Les opérations bancaires n'ont pas d'heure : midi évite les décalages de jour.
            when = parse_datetime(stamp).replace(hour=12)
            result.lignes.append(ParsedRow(
                date_heure=when, libelle=label, montant_fcfa=to_fcfa(value),
                sens="debit" if debit else "credit", source="Banque",
                type_operation=None, reference=None, ligne=num))
        except ValueError as exc:
            result.rejets.append(Rejet(num, ";".join(cells), str(exc)))
    return result


PARSERS = {"wave": parse_wave, "orange_money": parse_orange_money, "banque": parse_banque}


def parse_statement(data: bytes) -> ImportResult:
    text = decode(data)
    return PARSERS[detect_format(text)](text)
