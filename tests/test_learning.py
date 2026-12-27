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
        {"transaction_id": "T1", "user_id": "U1", "libelle": "Taxi Cisse", "categorie_initiale": "TRANSP",
         "categorie_corrigee": "FAMILLE", "date_correction": "2025-02-01 10:00:00"},
        {"transaction_id": "T2", "user_id": "U1", "libelle": "TAXI CISSE NGOR", "categorie_initiale": "TRANSP",
         "categorie_corrigee": "FAMILLE", "date_correction": "2025-01-01 10:00:00"},
        {"transaction_id": "T3", "user_id": "U1", "libelle": "taxi cisse", "categorie_initiale": "TRANSP",
         "categorie_corrigee": "FAMILLE", "date_correction": "2025-03-01 10:00:00"},
        {"transaction_id": "T4", "user_id": "U2", "libelle": "Taxi Cisse", "categorie_initiale": "TRANSP",
         "categorie_corrigee": "FAMILLE", "date_correction": "2025-04-01 10:00:00"},
    ])
    out = replay(corrections).set_index("transaction_id")
    assert out.loc["T2", "categorie_proposee"] == "TRANSP"
    assert out.loc["T1", "categorie_proposee"] == "FAMILLE"
    assert out.loc["T3", "categorie_proposee"] == "FAMILLE"
    assert out.loc["T4", "categorie_proposee"] == "TRANSP"


def test_operateurs_de_transport_inconnus_du_modele_sont_classes_transport():
    from datetime import datetime

    from app import config
    from app.core.categorizer import load_categorizer

    model = load_categorizer(str(config.MODELS_DIR))
    rows = [("Ticket Dakar Dem Dikk", 150, 12), ("Ticket Dakar Dem Dikk", 2500, 20), ("Ticket TER Diamniadio", 1500, 7),
            ("Senbus Thies", 3000, 9), ("Heetch", 2000, 22), ("Ticket restaurant Le Lagon", 6000, 13)]
    frame = pd.DataFrame([{"libelle": l, "type_operation": None, "sens": "debit", "source": "Wave",
                           "montant_fcfa": m, "date_heure": datetime(2026, 6, 3, h)} for l, m, h in rows])
    frame["type_operation"] = model.infer_types(frame)
    cats, confs = model.predict(frame)
    assert list(cats[:5]) == ["TRANSP"] * 5
    assert cats[5] == "RESTO"
    assert all(0 <= c <= 1 for c in confs)
