import json

from app import config
from app.core import assistant


def _ask(browser, question="Combien ai-je dépensé ?"):
    token = browser.csrf("/import")
    return browser.client.post("/api/assistant", json={"question": question, "csrf": token})


def test_assistant_reserve_aux_utilisateurs_connectes(browser):
    r = browser.client.post("/api/assistant", json={"question": "Bonjour", "csrf": ""})
    assert r.status_code == 401


def test_assistant_ne_voit_que_les_donnees_de_l_utilisateur(browser, other_browser, monkeypatch):
    sent = []
    monkeypatch.setattr(assistant, "call_gemini", lambda payload: sent.append(payload) or "Réponse simulée")

    browser.signup("awa@test.sn", nom="Awa Diop")
    browser.upload("wave_2026T1.csv")
    other_browser.signup("binta@test.sn")

    r = _ask(browser)
    assert r.status_code == 200 and r.json()["reponse"] == "Réponse simulée"
    context_a = sent[-1]["systemInstruction"]["parts"][0]["text"]
    assert "depenses_totales_par_mois" in context_a
    assert "awa@test.sn" not in json.dumps(sent[-1], ensure_ascii=False)

    assert _ask(other_browser).status_code == 200
    context_b = sent[-1]["systemInstruction"]["parts"][0]["text"]
    assert "aucun relevé importé" in context_b and "depenses_totales_par_mois" not in context_b


def test_assistant_sans_cle_repond_503(browser, monkeypatch):
    monkeypatch.setattr(config, "GEMINI_API_KEY", "")
    browser.signup("sans-cle@test.sn")
    r = _ask(browser)
    assert r.status_code == 503 and "GEMINI_API_KEY" in r.json()["detail"]


def test_assistant_refuse_une_question_vide_ou_sans_jeton(browser):
    browser.signup("vide@test.sn")
    assert _ask(browser, "   ").status_code == 400
    r = browser.client.post("/api/assistant", json={"question": "Bonjour", "csrf": "faux"})
    assert r.status_code == 403
