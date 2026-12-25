"""Création des tables et du référentiel des 15 catégories.

Appelé au démarrage de l'application ; peut aussi être lancé seul :
python -m app.init_db
"""
from sqlalchemy import select

from app.db import Base, SessionLocal, engine
from app.models import Category
from app.ui import CATEGORY_UI

CATEGORY_TYPES = {"EPARGNE": "neutre", "RETRAIT": "neutre", "REVENU": "revenu"}


def init_db() -> None:
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        existing = set(db.execute(select(Category.code)).scalars())
        for code, ui in CATEGORY_UI.items():
            if code not in existing:
                db.add(Category(code=code, libelle=ui["label"], type=CATEGORY_TYPES.get(code, "depense")))
        db.commit()


if __name__ == "__main__":
    init_db()
    print("Base initialisée.")
