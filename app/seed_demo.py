"""Comptes de démonstration : importe les relevés simulés de exports_bruts/.

Usage : python -m app.seed_demo

- demo@kalpe.sn  / kalpe-demo-2026 -> relevés de U0601 (4 fichiers)
- demo2@kalpe.sn / kalpe-demo-2026 -> relevés de U0602 (pour montrer le cloisonnement)

Des plafonds sont fixés à 115 % de la dépense médiane mensuelle de chaque
catégorie, pour que des alertes apparaissent dans le tableau de bord.
Le script est idempotent : le relancer ne crée aucun doublon.
"""
from __future__ import annotations

import pandas as pd
from sqlalchemy import select

from app import config
from app.auth import hash_password
from app.db import SessionLocal
from app.init_db import init_db
from app.models import Budget, User
from app.services import import_statement, spending_frame
from app.core.textnorm import CATEGORIES_DEPENSE

DEMO_PASSWORD = "kalpe-demo-2026"
DEMO_ACCOUNTS = [("demo@kalpe.sn", "Awa Diop (démo)", "U0601"), ("demo2@kalpe.sn", "Moussa Ndiaye (démo)", "U0602")]


def seed() -> None:
    init_db()
    folder = config.DATA_DIR / "exports_bruts"
    if not folder.exists():
        raise SystemExit(f"{folder} introuvable : décompresser kalpe_datasets.zip dans data/ (voir README)")
    with SessionLocal() as db:
        for email, name, source_user in DEMO_ACCOUNTS:
            user = db.execute(select(User).where(User.email == email)).scalar_one_or_none()
            if user is None:
                user = User(email=email, nom=name, password_hash=hash_password(DEMO_PASSWORD))
                db.add(user)
                db.commit()
            for path in sorted(folder.glob(f"{source_user}_*.csv")):
                record = import_statement(db, user, path.name, path.read_bytes())
                print(f"{email} <- {path.name} : {record.lignes_importees} importées, "
                      f"{record.lignes_doublons} doublons, {record.lignes_rejetees} rejetées ({record.duree_ms} ms)")

            if not db.execute(select(Budget).where(Budget.user_id == user.id)).first():
                df = spending_frame(db, user)
                debits = df[(df.sens == "debit") & df.categorie.isin(CATEGORIES_DEPENSE)]
                monthly = debits.groupby(["categorie", "mois"]).montant_fcfa.sum().unstack().fillna(0)
                for cat, med in monthly.median(axis=1).items():
                    if med > 0:
                        db.add(Budget(user_id=user.id, categorie=cat, plafond_fcfa=int(round(med * 1.15, -2)) or 100))
                db.commit()
    print(f"Comptes prêts — mot de passe : {DEMO_PASSWORD}")


if __name__ == "__main__":
    pd.set_option("display.width", 120)
    seed()
