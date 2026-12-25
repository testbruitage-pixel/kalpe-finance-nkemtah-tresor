"""Mémoire de corrections : variantes d'un même libellé et rejeu sans fuite du futur."""
import pandas as pd

from app.core.learning import CorrectionMemory
from app.core.textnorm import merchant_key
from ml.replay_corrections import replay


def test_cle_commerce_ignore_casse_accents_prefixes_et_quartier():
    variants = ["PAIEMENT MARCHAND Tangana Sy Pikine 2", "cb tangana sy", "Achat Tangana Sy",
                "AchatT angana Sy", "PAIEMENTTANGANA SY", "Paement Tangana Sy Médina"]
    assert {merchant_key(v) for v in variants} == {"tangana sy"}


def test_memoire_reconnait_fautes_de_frappe_et_abreviations():
    memory = CorrectionMemory()
    memory.add("Paiement Groupe Diop", "ALIM", "FAMILLE")
    for variant in ["GROUPE DOIP", "CB Gropue Diop", "Groupe Diop Colobane", "groupe diop"]:
        learned = memory.lookup(variant, "ALIM")
        assert learned is not None and learned.categorie == "FAMILLE", variant
    assert memory.lookup("Boulangerie Ndiaye", "ALIM") is None


def test_rejeu_n_utilise_que_les_corrections_anterieures():
    corrections = pd.DataFrame([
        # la 2e ligne est datée AVANT la 1re : elle ne peut pas profiter de la 1re
        {"transaction_id": "T1", "user_id": "U1", "libelle": "Taxi Cisse", "categorie_initiale": "TRANSP",
         "categorie_corrigee": "FAMILLE", "date_correction": "2025-02-01 10:00:00"},
        {"transaction_id": "T2", "user_id": "U1", "libelle": "TAXI CISSE NGOR", "categorie_initiale": "TRANSP",
         "categorie_corrigee": "FAMILLE", "date_correction": "2025-01-01 10:00:00"},
        {"transaction_id": "T3", "user_id": "U1", "libelle": "taxi cisse", "categorie_initiale": "TRANSP",
         "categorie_corrigee": "FAMILLE", "date_correction": "2025-03-01 10:00:00"},
        # autre utilisateur : la mémoire de U1 ne s'applique pas
        {"transaction_id": "T4", "user_id": "U2", "libelle": "Taxi Cisse", "categorie_initiale": "TRANSP",
         "categorie_corrigee": "FAMILLE", "date_correction": "2025-04-01 10:00:00"},
    ])
    out = replay(corrections).set_index("transaction_id")
    assert out.loc["T2", "categorie_proposee"] == "TRANSP"   # première du couple : non devinable
    assert out.loc["T1", "categorie_proposee"] == "FAMILLE"
    assert out.loc["T3", "categorie_proposee"] == "FAMILLE"
    assert out.loc["T4", "categorie_proposee"] == "TRANSP"
