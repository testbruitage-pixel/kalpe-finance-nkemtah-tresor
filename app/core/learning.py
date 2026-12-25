"""Mémoire des corrections d'un utilisateur (EF6).

Une correction est enregistrée sous la « clé commerce » du libellé
(voir textnorm.merchant_key). Pour une nouvelle opération du même utilisateur :

1. clé identique                      -> catégorie corrigée, confiance 0,99 ;
2. clé proche (faute de frappe,
   abréviation, autre quartier)       -> catégorie corrigée, confiance 0,90 ;
3. aucune correction proche            -> on garde la proposition du modèle.

La mémoire est propre à un utilisateur : elle n'est jamais partagée, et elle
s'applique dès l'enregistrement de la correction, sans réentraînement.
"""
from __future__ import annotations

from dataclasses import dataclass

from rapidfuzz import fuzz

from app.core.textnorm import merchant_key

FUZZY_THRESHOLD = 85


@dataclass
class Learned:
    categorie: str
    confiance: float
    regle: str           # "exacte" ou "approchee"
    cle: str


@dataclass
class _Entry:
    cle: str
    categorie_initiale: str
    categorie_corrigee: str


def _similar(a: str, b: str) -> float:
    """Similarité entre deux clés commerce, robuste aux abréviations et fautes de frappe."""
    if not a or not b:
        return 0.0
    score = fuzz.ratio(a, b)
    # abréviation : « tang » pour « tangana sy », « boulang » pour « boulangerie ndiaye »
    short, long_ = sorted((a, b), key=len)
    if len(short) >= 4 and long_.startswith(short):
        score = max(score, 90.0)
    # mots dans un autre ordre ou mot supplémentaire (« groupe diop » / « groupe diop ets »)
    score = max(score, fuzz.token_set_ratio(a, b) if min(len(a), len(b)) >= 6 else 0)
    # abréviation mot à mot : « pizz fatou » / « pizzeria fatou », « boul diouf » / « boulangerie diouf »
    if _token_prefix_match(a.split(), b.split()) or _token_prefix_match(b.split(), a.split()):
        score = max(score, 88.0)
    return score


def _token_prefix_match(short: list[str], long_: list[str]) -> bool:
    """Chaque mot de `short` abrège le mot de même rang de `long_` (au moins un mot entier commun)."""
    if not short or len(short) != len(long_):
        return False
    full_words = 0
    for s, l in zip(short, long_):
        if s == l:
            full_words += 1
        elif not (len(s) >= 3 and l.startswith(s)):
            return False
    return full_words >= 1


class CorrectionMemory:
    """Corrections d'un seul utilisateur, de la plus ancienne à la plus récente."""

    def __init__(self) -> None:
        self._entries: list[_Entry] = []
        self._exact: dict[str, str] = {}

    def __len__(self) -> int:
        return len(self._entries)

    def add(self, libelle: str, categorie_initiale: str, categorie_corrigee: str) -> None:
        cle = merchant_key(libelle)
        self._entries.append(_Entry(cle, categorie_initiale, categorie_corrigee))
        self._exact[cle] = categorie_corrigee  # la correction la plus récente l'emporte

    def lookup(self, libelle: str, categorie_initiale: str | None = None) -> Learned | None:
        cle = merchant_key(libelle)
        if not cle:
            return None
        if cle in self._exact:
            return Learned(self._exact[cle], 0.99, "exacte", cle)
        best: tuple[float, int, _Entry] | None = None
        for rank, entry in enumerate(self._entries):
            score = _similar(cle, entry.cle)
            if score < FUZZY_THRESHOLD:
                continue
            # à score égal : même catégorie de départ d'abord, puis la plus récente
            same_start = categorie_initiale is not None and entry.categorie_initiale == categorie_initiale
            candidate = (score + (5 if same_start else 0), rank, entry)
            if best is None or candidate[:2] > best[:2]:
                best = candidate
        if best is None:
            return None
        return Learned(best[2].categorie_corrigee, 0.90, "approchee", best[2].cle)
