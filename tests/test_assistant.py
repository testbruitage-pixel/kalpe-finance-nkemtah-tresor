import json

import pytest
from sqlalchemy import func, select

from app import config
from app.core import assistant
from app.models import AssistantAction, Budget, Transaction


def call(name, **args):
    return {"id": f"appel_{name}", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}


@pytest.fixture
def llm(monkeypatch):
    script = {"rounds": [], "seen": []}
    monkeypatch.setattr(config, "GEMINI_API_KEY", "cle-de-test")
    monkeypatch.setattr(config, "OPENAI_API_KEY", "")
    assistant._cooldown.clear()

    def fake_round(provider, messages, tools):
        script["seen"].append([dict(m) for m in messages])
        yield from script["rounds"].pop(0)

    monkeypatch.setattr(assistant, "stream_round", fake_round)
    return script


def ask(browser, question="Combien ai-je dépensé ?"):
    token = browser.csrf("/import")
    r = browser.client.post("/api/assistant", json={"question": question, "csrf": token})
    events = [json.loads(line) for line in r.text.splitlines() if line.strip()]
    return r, events


def decide(browser, action_id, decision="confirmer"):
    token = browser.csrf("/import")
    return browser.client.post(f"/api/assistant/actions/{action_id}", json={"decision": decision, "csrf": token})


def text_of(events):
    return "".join(e["v"] for e in events if e["t"] == "texte")


def test_assistant_reserve_aux_utilisateurs_connectes(browser):
    r = browser.client.post("/api/assistant", json={"question": "Bonjour", "csrf": ""})
    assert r.status_code == 401


def test_assistant_refuse_une_question_vide_ou_sans_jeton(browser):
    browser.signup("vide@test.sn")
    assert ask(browser, "   ")[0].status_code == 400
    r = browser.client.post("/api/assistant", json={"question": "Bonjour", "csrf": "faux"})
    assert r.status_code == 403


def test_reponse_en_flux_avec_toutes_les_transactions_de_l_utilisateur_seulement(browser, other_browser, llm):
    browser.signup("awa@test.sn", nom="Awa Diop")
    browser.upload("wave_2026T1.csv")
    other_browser.signup("binta@test.sn")
    other_browser.upload("orange_money.csv")
    llm["rounds"] = [[("delta", "Vous avez "), ("delta", "dépensé 88 500 F.")]]

    r, events = ask(browser)
    assert r.status_code == 200 and r.headers["content-type"].startswith("application/x-ndjson")
    assert text_of(events) == "Vous avez dépensé 88 500 F." and events[-1]["t"] == "fin"
    prompt = llm["seen"][0][0]["content"]
    assert "Tangana" in prompt and "awa@test.sn" not in prompt
    assert "Orange" not in prompt.split("Transactions (")[1]


def test_outil_de_recherche_limite_a_l_utilisateur(browser, other_browser, llm):
    browser.signup("a@test.sn")
    browser.upload("wave_2026T1.csv")
    other_browser.signup("b@test.sn")
    llm["rounds"] = [[("tool_calls", [call("chercher_transactions", texte="Tangana")])], [("delta", "Rien.")]]

    ask(other_browser, "Combien chez Tangana ?")
    tool_result = json.loads(llm["seen"][1][-1]["content"])
    assert tool_result["nombre"] == 0 and tool_result["lignes"] == []


def test_ajout_propose_puis_execute_seulement_apres_confirmation(browser, llm, db):
    browser.signup("ajout@test.sn")
    llm["rounds"] = [[("tool_calls", [call("proposer_ajout", date="2026-06-10", libelle="Taxi Sandaga",
                                           montant=3500, sens="debit")])]]
    _, events = ask(browser, "Ajoute 3 500 F de taxi le 10 juin")
    actions = [e for e in events if e["t"] == "action"]
    assert len(actions) == 1 and actions[0]["type"] == "ajout" and "Taxi Sandaga" in actions[0]["resume"]
    assert "Confirmer" in text_of(events)
    assert db.execute(select(func.count()).select_from(Transaction)).scalar_one() == 0

    r = decide(browser, actions[0]["id"])
    assert r.status_code == 200 and r.json()["statut"] == "confirmee"
    tx = db.execute(select(Transaction)).scalar_one()
    assert (tx.libelle, tx.montant_fcfa, tx.sens, tx.source) == ("Taxi Sandaga", 3500, "debit", "Espèces")
    assert tx.categorie and 0 <= tx.confiance <= 1
    assert decide(browser, actions[0]["id"]).status_code == 409


def test_suppression_annulee_ne_supprime_rien(browser, llm, db):
    browser.signup("annule@test.sn")
    browser.upload("wave_2026T1.csv")
    tx_id = db.execute(select(Transaction.id)).scalars().first()
    llm["rounds"] = [[("tool_calls", [call("proposer_suppression", transaction_ids=[tx_id])])]]
    _, events = ask(browser, "Supprime cette opération")
    action = next(e for e in events if e["t"] == "action")

    r = decide(browser, action["id"], "annuler")
    assert r.json()["statut"] == "annulee"
    assert db.get(Transaction, tx_id) is not None
    assert db.get(AssistantAction, action["id"]).statut == "annulee"


def test_modification_et_plafond_confirmes(browser, llm, db):
    browser.signup("modif@test.sn")
    browser.upload("wave_2026T1.csv")
    tx_id = db.execute(select(Transaction.id).where(Transaction.libelle.ilike("%Tangana%"))).scalars().first()
    llm["rounds"] = [[("tool_calls", [call("proposer_modification", transaction_id=tx_id, montant=2000, categorie="LOISIR"),
                                      call("proposer_plafond", categorie="RESTO", montant=25000)])]]
    _, events = ask(browser, "Corrige le Tangana à 2000 F en loisirs et mets un plafond de 25 000 F")
    actions = [e for e in events if e["t"] == "action"]
    assert [a["type"] for a in actions] == ["modification", "plafond"]
    for a in actions:
        assert decide(browser, a["id"]).status_code == 200
    db.expire_all()
    tx = db.get(Transaction, tx_id)
    assert (tx.montant_fcfa, tx.categorie, tx.origine_categorie) == (2000, "LOISIR", "manuel")
    assert db.execute(select(Budget.plafond_fcfa).where(Budget.categorie == "RESTO")).scalar_one() == 25000


def test_impossible_de_viser_les_donnees_d_un_autre(browser, other_browser, llm, db):
    browser.signup("proprio@test.sn")
    browser.upload("wave_2026T1.csv")
    tx_id = db.execute(select(Transaction.id)).scalars().first()
    other_browser.signup("intrus@test.sn")
    llm["rounds"] = [[("tool_calls", [call("proposer_suppression", transaction_ids=[tx_id])])], [("delta", "Introuvable.")]]
    _, events = ask(other_browser, f"Supprime la transaction {tx_id}")
    assert not [e for e in events if e["t"] == "action"]
    assert "introuvable" in llm["seen"][1][-1]["content"]

    llm["rounds"] = [[("tool_calls", [call("proposer_suppression", transaction_ids=[tx_id])])]]
    _, events = ask(browser, "Supprime-la")
    action = next(e for e in events if e["t"] == "action")
    assert decide(other_browser, action["id"]).status_code == 404
    assert db.get(Transaction, tx_id) is not None


def test_bascule_vers_le_fournisseur_suivant_puis_erreur_claire(browser, monkeypatch):
    monkeypatch.setattr(config, "OPENAI_API_KEY", "cle-sans-credit")
    monkeypatch.setattr(config, "GEMINI_API_KEY", "cle-gemini")
    assistant._cooldown.clear()
    tried = []

    def failing(provider, messages, tools):
        tried.append(provider.name)
        raise assistant.AssistantUnavailable("quota", 429)
        yield

    monkeypatch.setattr(assistant, "stream_round", failing)
    browser.signup("panne@test.sn")
    _, events = ask(browser)
    assert tried[0] == "openai" and "gemini" in tried
    assert events[-2]["t"] == "erreur" and "indisponible" in events[-2]["v"]
    assert "openaigpt-4.1-mini" in assistant._cooldown


def test_assistant_sans_cle(browser, monkeypatch):
    monkeypatch.setattr(config, "GEMINI_API_KEY", "")
    monkeypatch.setattr(config, "OPENAI_API_KEY", "")
    browser.signup("sans-cle@test.sn")
    _, events = ask(browser)
    assert events[-2]["t"] == "erreur" and "non configuré" in events[-2]["v"]
