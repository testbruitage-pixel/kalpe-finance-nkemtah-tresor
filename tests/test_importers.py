"""EF3 — les trois formats s'importent sans retouche ; les lignes rejetées ont un motif."""
from datetime import datetime

from app.core.importers import assign_fingerprints, parse_statement
from tests.conftest import fixture_bytes


def test_import_wave():
    result = parse_statement(fixture_bytes("wave_2026T1.csv"))
    assert result.format == "wave" and not result.rejets
    assert len(result.lignes) == 7
    first = result.lignes[0]
    assert first.date_heure == datetime(2026, 1, 5, 10, 0)
    assert (first.montant_fcfa, first.sens, first.reference) == (85000, "debit", "WV9000001")
    assert first.libelle == "Transfert à Fatou D. loyer"
    salaire = result.lignes[3]
    assert (salaire.montant_fcfa, salaire.sens) == (250000, "credit")


def test_import_orange_money_cp1252():
    result = parse_statement(fixture_bytes("orange_money.csv"))
    assert result.format == "orange_money" and not result.rejets
    assert [r.montant_fcfa for r in result.lignes] == [1200, 5000, 25000, 17700]
    assert result.lignes[0].date_heure == datetime(2026, 1, 3, 10, 34)
    assert result.lignes[2].libelle == "Reçu de Mamadou F." and result.lignes[2].sens == "credit"
    assert result.lignes[1].type_operation == "achat_credit"


def test_import_banque_bom_entete_debit_credit():
    result = parse_statement(fixture_bytes("banque.csv"))
    assert result.format == "banque" and not result.rejets
    assert len(result.lignes) == 5
    assert (result.lignes[0].montant_fcfa, result.lignes[0].sens) == (1500, "debit")
    assert (result.lignes[1].montant_fcfa, result.lignes[1].sens) == (463500, "credit")
    assert result.lignes[0].reference is None


def test_lignes_rejetees_avec_motif():
    result = parse_statement(fixture_bytes("wave_lignes_invalides.csv"))
    assert len(result.lignes) == 1
    motifs = {r.ligne: r.motif for r in result.rejets}
    assert set(motifs) == {3, 4, 5, 6}
    assert "date" in motifs[3] and "montant" in motifs[4] and "devise" in motifs[5] and "colonnes" in motifs[6]


def test_banque_deux_achats_identiques_le_meme_jour_restent_distincts():
    rows = parse_statement(fixture_bytes("banque.csv")).lignes
    assign_fingerprints(1, rows)
    assert len({r.empreinte for r in rows}) == len(rows)
