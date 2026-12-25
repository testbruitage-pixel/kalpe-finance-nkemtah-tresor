"""Tests de l'application : comptes (EF1), cloisonnement (EF2), doublons (EF4),
catégorie et confiance (EF5), correction apprise (EF6), performance."""
import time

from sqlalchemy import func, select

from app.auth import verify_password
from app.models import Transaction, User
from app.services import import_statement
from tests.conftest import fixture_bytes


def _count(db, user_id=None, month=None):
    q = select(func.count()).select_from(Transaction)
    if user_id:
        q = q.where(Transaction.user_id == user_id)
    if month:
        q = q.where(func.to_char(Transaction.date_heure, "YYYY-MM") == month)
    return db.execute(q).scalar_one()


def test_mot_de_passe_hache_et_page_privee_redirigee(browser, db):
    # visiteur non connecté -> redirection vers la connexion
    r = browser.client.get("/tableau-de-bord", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("/connexion")

    assert browser.signup("awa@test.sn", "secret-123456").status_code == 303
    user = db.execute(select(User).where(User.email == "awa@test.sn")).scalar_one()
    assert user.password_hash != "secret-123456" and user.password_hash.startswith("$2")
    assert verify_password("secret-123456", user.password_hash)
    assert browser.client.get("/tableau-de-bord").status_code == 200

    token = browser.csrf("/import")
    browser.client.post("/deconnexion", data={"csrf": token})
    assert browser.client.get("/transactions", follow_redirects=False).status_code == 303


def test_connexion_refusee_si_mauvais_mot_de_passe(browser):
    browser.signup("moussa@test.sn", "bon-mot-de-passe")
    browser.client.cookies.clear()
    token = browser.csrf("/connexion")
    r = browser.client.post("/connexion", data={"email": "moussa@test.sn", "mot_de_passe": "faux-mot-de-passe",
                                                "csrf": token}, follow_redirects=False)
    assert r.status_code == 401


def test_cloisonnement_404_sur_la_transaction_d_un_autre(browser, other_browser, db):
    browser.signup("a@test.sn")
    browser.upload("wave_2026T1.csv")
    tx_a = db.execute(select(Transaction.id)).scalars().first()

    other_browser.signup("b@test.sn")
    assert other_browser.client.get(f"/api/transactions/{tx_a}").status_code == 404
    assert other_browser.client.get(f"/transactions/{tx_a}").status_code == 404
    token = other_browser.csrf("/import")
    r = other_browser.client.post(f"/transactions/{tx_a}/categorie", data={"categorie": "LOISIR", "csrf": token})
    assert r.status_code == 404
    assert db.get(Transaction, tx_a).categorie != "LOISIR" or db.get(Transaction, tx_a).origine_categorie != "manuel"
    # le propriétaire, lui, y a accès
    assert browser.client.get(f"/api/transactions/{tx_a}").status_code == 200


def test_deux_fichiers_wave_mars_compte_une_seule_fois(browser, db):
    browser.signup("c@test.sn")
    r = browser.upload("wave_2026T1.csv", "wave_mars_juin.csv")
    assert r.status_code == 200
    user = db.execute(select(User)).scalar_one()
    assert _count(db, user.id) == 10           # 7 + 6 lignes dont 3 de mars en commun
    assert _count(db, user.id, "2026-03") == 3
    # réimporter tout ne change rien
    browser.upload("wave_mars_juin.csv", "banque.csv")
    browser.upload("banque.csv")
    assert _count(db, user.id) == 15


def test_meme_fichier_chez_deux_utilisateurs_n_est_pas_un_doublon(db):
    a, b = User(email="x@t.sn", nom="x", password_hash="h"), User(email="y@t.sn", nom="y", password_hash="h")
    db.add_all([a, b])
    db.commit()
    import_statement(db, a, "w.csv", fixture_bytes("wave_2026T1.csv"))
    record = import_statement(db, b, "w.csv", fixture_bytes("wave_2026T1.csv"))
    assert record.lignes_importees == 7 and _count(db) == 14


def test_categorie_et_confiance_pour_chaque_transaction(db):
    user = User(email="z@t.sn", nom="z", password_hash="h")
    db.add(user)
    db.commit()
    for name in ["wave_2026T1.csv", "orange_money.csv", "banque.csv"]:
        import_statement(db, user, name, fixture_bytes(name))
    rows = db.execute(select(Transaction)).scalars().all()
    assert rows and all(r.categorie and 0 < r.confiance <= 1 for r in rows)
    by_label = {r.libelle: r.categorie for r in rows}
    assert by_label["VIR SALAIRE fevrier"] == "REVENU"
    assert by_label["Pass internet 5 Go"] == "TELECOM"
    assert by_label["RETRAIT DAB OUAKAM"] == "RETRAIT"


def test_correction_apprise_pour_cet_utilisateur_seulement(browser, other_browser, db):
    browser.signup("d@test.sn")
    other_browser.signup("e@test.sn")
    browser.upload("wave_2026T1.csv")
    other_browser.upload("wave_2026T1.csv")
    user_d = db.execute(select(User).where(User.email == "d@test.sn")).scalar_one()
    tangana = db.execute(select(Transaction).where(Transaction.user_id == user_d.id,
                                                   Transaction.libelle == "CB Tangana Sy Pikine")).scalar_one()
    token = browser.csrf("/import")
    browser.client.post(f"/transactions/{tangana.id}/categorie", data={"categorie": "FAMILLE", "csrf": token})

    # l'opération suivante chez ce commerce (autre libellé, autre fichier) prend la catégorie corrigée
    browser.upload("wave_mars_juin.csv")
    db.expire_all()
    later = db.execute(select(Transaction).where(Transaction.user_id == user_d.id,
                                                 Transaction.libelle == "ACHAT TANGANA SY OUAKAM")).scalar_one()
    assert (later.categorie, later.origine_categorie) == ("FAMILLE", "correction")
    # « Paiement Tangana Sy », déjà importée, a été mise à jour immédiatement
    earlier = db.execute(select(Transaction).where(Transaction.user_id == user_d.id,
                                                   Transaction.libelle == "Paiement Tangana Sy")).scalar_one()
    assert earlier.categorie == "FAMILLE"

    # l'autre utilisateur n'est pas affecté
    other_browser.upload("wave_mars_juin.csv")
    user_e = db.execute(select(User).where(User.email == "e@test.sn")).scalar_one()
    other = db.execute(select(Transaction).where(Transaction.user_id == user_e.id,
                                                 Transaction.libelle == "ACHAT TANGANA SY OUAKAM")).scalar_one()
    assert other.categorie != "FAMILLE" and other.origine_categorie == "modele"


def test_import_1000_lignes_en_moins_de_10_secondes(db):
    user = User(email="perf@t.sn", nom="perf", password_hash="h")
    db.add(user)
    db.commit()
    lines = ["Transaction ID,Timestamp,Description,Amount,Currency"]
    labels = ["CB Tangana Sy", "Taxi Yango", "Superette Liberté 6", "Pass internet 1 Go", "Transfert à Awa loyer"]
    for i in range(1000):
        lines.append(f"WV8{i:06d},2026-0{1 + i % 6}-{1 + i % 28:02d}T12:00:00Z,{labels[i % 5]} {i},-{500 + i},XOF")
    data = ("\n".join(lines) + "\n").encode("utf-8")
    start = time.perf_counter()
    record = import_statement(db, user, "perf.csv", data)
    elapsed = time.perf_counter() - start
    assert record.lignes_importees == 1000
    assert elapsed < 10, f"import trop lent : {elapsed:.1f} s"


def test_export_csv_ne_contient_que_mes_operations(browser, other_browser, db):
    browser.signup("a@test.sn")
    browser.upload("wave_2026T1.csv")
    other_browser.signup("b@test.sn")
    other_browser.upload("orange_money.csv")
    user_a = db.execute(select(User).where(User.email == "a@test.sn")).scalar_one()

    r = browser.client.get("/transactions/export.csv")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    lines = r.content.decode("utf-8-sig").strip().split("\n")
    assert lines[0].startswith("date_heure;source;")
    assert len(lines) - 1 == _count(db, user_a.id)
    assert all(";Wave;" in line for line in lines[1:])   # rien de l'Orange Money de l'autre compte

    # sans session : redirection, pas de fuite
    browser.client.cookies.clear()
    assert browser.client.get("/transactions/export.csv", follow_redirects=False).status_code == 303
