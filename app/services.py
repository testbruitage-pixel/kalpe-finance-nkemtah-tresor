from __future__ import annotations

import time
import uuid
from dataclasses import dataclass
from datetime import date, datetime

import pandas as pd
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app import config
from app.core.categorizer import load_categorizer
from app.core.forecast import median_last
from app.core.importers import assign_fingerprints, parse_statement
from app.core.learning import CorrectionMemory
from app.core.textnorm import CATEGORIES, CATEGORIES_DEPENSE, merchant_key
from app.models import Budget, Correction, ImportReject, StatementImport, Transaction, User
from app.ui import CATEGORY_UI


def load_memory(db: Session, user_id: int) -> CorrectionMemory:
    memory = CorrectionMemory()
    rows = db.execute(select(Correction).where(Correction.user_id == user_id)
                      .order_by(Correction.created_at, Correction.id)).scalars()
    for c in rows:
        memory.add(c.libelle, c.categorie_initiale, c.categorie_corrigee)
    return memory


def import_statement(db: Session, user: User, filename: str, data: bytes) -> StatementImport:
    started = time.perf_counter()
    parsed = parse_statement(data)
    assign_fingerprints(user.id, parsed.lignes)

    record = StatementImport(user_id=user.id, fichier=filename[:255], format=parsed.format,
                             lignes_lues=len(parsed.lignes) + len(parsed.rejets),
                             lignes_rejetees=len(parsed.rejets))
    record.rejets = [ImportReject(ligne=r.ligne, contenu=r.contenu[:2000], motif=r.motif[:255])
                     for r in parsed.rejets]
    db.add(record)
    db.flush()

    prints = [r.empreinte for r in parsed.lignes]
    existing = set(db.execute(select(Transaction.empreinte).where(
        Transaction.user_id == user.id, Transaction.empreinte.in_(prints))).scalars()) if prints else set()
    fresh, seen = [], set()
    for row in parsed.lignes:
        if row.empreinte in existing or row.empreinte in seen:
            continue
        seen.add(row.empreinte)
        fresh.append(row)

    if fresh:
        frame = pd.DataFrame([{
            "libelle": r.libelle, "type_operation": r.type_operation, "sens": r.sens, "source": r.source,
            "montant_fcfa": r.montant_fcfa, "date_heure": r.date_heure} for r in fresh])
        model = load_categorizer(str(config.MODELS_DIR))
        frame["type_operation"] = model.infer_types(frame)
        cats, confs = model.predict(frame)
        memory = load_memory(db, user.id)

        values = []
        for r, op, cat, conf in zip(fresh, frame["type_operation"], cats, confs):
            origine = "modele"
            learned = memory.lookup(r.libelle, cat) if len(memory) else None
            if learned is not None:
                cat, conf, origine = learned.categorie, learned.confiance, "correction"
            values.append({
                "user_id": user.id, "import_id": record.id, "empreinte": r.empreinte,
                "reference": r.reference, "date_heure": r.date_heure, "source": r.source,
                "type_operation": op, "libelle": r.libelle[:255], "cle_commerce": merchant_key(r.libelle)[:255],
                "montant_fcfa": r.montant_fcfa, "sens": r.sens, "categorie": str(cat),
                "confiance": round(float(conf), 4), "origine_categorie": origine,
            })
        stmt = pg_insert(Transaction).values(values).on_conflict_do_nothing(
            constraint="uq_transaction_user_empreinte").returning(Transaction.id)
        inserted = len(db.execute(stmt).all())
    else:
        inserted = 0

    record.lignes_importees = inserted
    record.lignes_doublons = len(parsed.lignes) - inserted
    record.duree_ms = int((time.perf_counter() - started) * 1000)
    db.commit()
    return record


def get_user_transaction(db: Session, user: User, transaction_id: int) -> Transaction | None:
    return db.execute(select(Transaction).where(
        Transaction.id == transaction_id, Transaction.user_id == user.id)).scalar_one_or_none()


def correct_transaction(db: Session, user: User, tx: Transaction, new_category: str) -> int:
    if new_category not in CATEGORIES:
        raise ValueError("catégorie inconnue")
    if new_category == tx.categorie:
        return 0
    db.add(Correction(user_id=user.id, transaction_id=tx.id, cle_commerce=tx.cle_commerce,
                      libelle=tx.libelle, categorie_initiale=tx.categorie, categorie_corrigee=new_category))
    tx.categorie, tx.confiance, tx.origine_categorie = new_category, 1.0, "manuel"
    db.flush()

    memory = load_memory(db, user.id)
    updated = 1
    others = db.execute(select(Transaction).where(
        Transaction.user_id == user.id, Transaction.id != tx.id,
        Transaction.origine_categorie != "manuel")).scalars()
    for other in others:
        learned = memory.lookup(other.libelle, other.categorie)
        if learned is not None and learned.categorie != other.categorie:
            other.categorie, other.confiance, other.origine_categorie = learned.categorie, learned.confiance, "correction"
            updated += 1
    db.commit()
    return updated


def categorize_one(db: Session, user: User, libelle: str, montant: int, sens: str, source: str,
                   when: datetime) -> tuple[str, str, float, str]:
    frame = pd.DataFrame([{"libelle": libelle, "type_operation": None, "sens": sens, "source": source,
                           "montant_fcfa": montant, "date_heure": when}])
    model = load_categorizer(str(config.MODELS_DIR))
    frame["type_operation"] = model.infer_types(frame)
    cats, confs = model.predict(frame)
    cat, conf, origine = str(cats[0]), float(confs[0]), "modele"
    memory = load_memory(db, user.id)
    learned = memory.lookup(libelle, cat) if len(memory) else None
    if learned is not None:
        cat, conf, origine = learned.categorie, learned.confiance, "correction"
    return str(frame["type_operation"].iloc[0]), cat, round(conf, 4), origine


def add_manual_transaction(db: Session, user: User, when: datetime, libelle: str, montant: int, sens: str,
                           categorie: str | None = None, source: str = "Espèces") -> Transaction:
    if montant <= 0:
        raise ValueError("Le montant doit être positif")
    if sens not in {"debit", "credit"}:
        raise ValueError("Sens inconnu")
    if categorie is not None and categorie not in CATEGORIES:
        raise ValueError("Catégorie inconnue")
    libelle = libelle.strip()[:255] or "Opération manuelle"
    op, cat, conf, origine = categorize_one(db, user, libelle, montant, sens, source, when)
    if categorie is not None:
        cat, conf, origine = categorie, 1.0, "manuel"
    tx = Transaction(user_id=user.id, empreinte="manuel-" + uuid.uuid4().hex, date_heure=when, source=source,
                     type_operation=op, libelle=libelle, cle_commerce=merchant_key(libelle)[:255],
                     montant_fcfa=montant, sens=sens, categorie=cat, confiance=conf, origine_categorie=origine)
    db.add(tx)
    db.commit()
    return tx


def update_transaction(db: Session, user: User, tx: Transaction, libelle: str | None = None,
                       montant: int | None = None, when: datetime | None = None,
                       categorie: str | None = None) -> Transaction:
    if montant is not None:
        if montant <= 0:
            raise ValueError("Le montant doit être positif")
        tx.montant_fcfa = montant
    if libelle is not None and libelle.strip():
        tx.libelle = libelle.strip()[:255]
        tx.cle_commerce = merchant_key(tx.libelle)[:255]
    if when is not None:
        tx.date_heure = when
    db.commit()
    if categorie is not None and categorie != tx.categorie:
        correct_transaction(db, user, tx, categorie)
    return tx



@dataclass
class Period:
    start: date
    end: date

    @classmethod
    def from_months(cls, first: str, last: str) -> Period:
        a = pd.Period(first, "M")
        b = pd.Period(last, "M") + 1
        return cls(a.start_time.date(), b.start_time.date())


def user_months(db: Session, user: User) -> list[str]:
    first, last = db.execute(select(func.min(Transaction.date_heure), func.max(Transaction.date_heure))
                             .where(Transaction.user_id == user.id)).one()
    if first is None:
        return []
    return [str(p) for p in pd.period_range(first, last, freq="M")]


def spending_frame(db: Session, user: User, period: Period | None = None) -> pd.DataFrame:
    q = select(Transaction.date_heure, Transaction.categorie, Transaction.montant_fcfa, Transaction.sens).where(
        Transaction.user_id == user.id)
    if period:
        q = q.where(Transaction.date_heure >= period.start, Transaction.date_heure < period.end)
    df = pd.DataFrame(db.execute(q).all(), columns=["date_heure", "categorie", "montant_fcfa", "sens"])
    if df.empty:
        return df.assign(mois=pd.Series(dtype=str))
    df["mois"] = pd.to_datetime(df.date_heure).dt.to_period("M").astype(str)
    return df


def forecast_next_month(db: Session, user: User) -> tuple[str | None, pd.Series]:
    df = spending_frame(db, user)
    months = user_months(db, user)
    if df.empty or not months:
        return None, pd.Series(dtype=float)
    spend = df[(df.sens == "debit") & df.categorie.isin(CATEGORIES_DEPENSE)]
    matrix = (spend.groupby(["categorie", "mois"]).montant_fcfa.sum().unstack("mois")
              .reindex(index=CATEGORIES_DEPENSE, columns=months).fillna(0.0))
    target = str(pd.Period(months[-1], "M") + 1)
    return target, median_last(matrix, 6).round()


def budget_status(db: Session, user: User, month: str, forecast: pd.Series | None = None) -> list[dict]:
    budgets = {b.categorie: b.plafond_fcfa for b in db.execute(
        select(Budget).where(Budget.user_id == user.id)).scalars()}
    period = Period.from_months(month, month)
    df = spending_frame(db, user, period)
    spent = df[df.sens == "debit"].groupby("categorie").montant_fcfa.sum() if not df.empty else pd.Series(dtype=float)

    last_day = db.execute(select(func.max(Transaction.date_heure)).where(
        Transaction.user_id == user.id, Transaction.date_heure >= period.start,
        Transaction.date_heure < period.end)).scalar()
    days_in_month = pd.Period(month, "M").days_in_month
    elapsed = last_day.day if last_day else days_in_month

    rows = []
    for cat in CATEGORIES_DEPENSE:
        cap = budgets.get(cat)
        value = float(spent.get(cat, 0))
        projected = value * days_in_month / elapsed if elapsed < days_in_month else value
        if forecast is not None and cat in forecast.index:
            projected = max(projected, float(forecast[cat])) if elapsed < days_in_month else projected
        if cap:
            if value > cap:
                level = "depasse"
            elif projected > cap or value >= 0.8 * cap:
                level = "risque"
            else:
                level = "ok"
        else:
            level = "sans_plafond"
        rows.append({"categorie": cat, "depense": value, "plafond": cap, "projection": projected,
                     "niveau": level, "ratio": (value / cap) if cap else None})
    return rows


def set_budget(db: Session, user: User, category: str, amount: int | None) -> None:
    if category not in CATEGORIES_DEPENSE:
        raise ValueError("catégorie inconnue")
    current = db.execute(select(Budget).where(Budget.user_id == user.id, Budget.categorie == category)
                         ).scalar_one_or_none()
    if not amount:
        if current:
            db.delete(current)
    elif current:
        current.plafond_fcfa = amount
    else:
        db.add(Budget(user_id=user.id, categorie=category, plafond_fcfa=amount))
    db.commit()


def category_label(code: str) -> str:
    return CATEGORY_UI.get(code, {}).get("label", code)


def assistant_context(db: Session, user: User) -> dict:
    months = user_months(db, user)
    if not months:
        return {"donnees": "aucun relevé importé pour l'instant"}
    df = spending_frame(db, user)
    debits = df[(df.sens == "debit") & df.categorie.isin(CATEGORIES_DEPENSE)]
    recent = months[-6:]
    by_cat_month = (debits[debits.mois.isin(recent)].groupby(["categorie", "mois"]).montant_fcfa.sum()
                    .unstack("mois").reindex(columns=recent).fillna(0))
    target, forecast = forecast_next_month(db, user)
    last = months[-1]
    top = db.execute(select(Transaction.cle_commerce, Transaction.categorie, func.sum(Transaction.montant_fcfa),
                            func.count()).where(
        Transaction.user_id == user.id, Transaction.sens == "debit",
        func.to_char(Transaction.date_heure, "YYYY-MM") == last)
        .group_by(Transaction.cle_commerce, Transaction.categorie)
        .order_by(func.sum(Transaction.montant_fcfa).desc()).limit(10)).all()
    return {
        "mois_disponibles": f"{months[0]} à {last}",
        "dernier_mois_importe": last,
        "depenses_totales_par_mois": {m: int(v) for m, v in debits.groupby("mois").montant_fcfa.sum()
                                      .reindex(months[-12:], fill_value=0).items()},
        "revenus_par_mois": {m: int(v) for m, v in df[df.sens == "credit"].groupby("mois").montant_fcfa.sum()
                             .reindex(months[-12:], fill_value=0).items()},
        "depenses_par_categorie_6_derniers_mois": {
            category_label(c): {m: int(v) for m, v in row.items()} for c, row in by_cat_month.iterrows()},
        "plafonds_du_dernier_mois": [
            {"categorie": category_label(s["categorie"]), "plafond": s["plafond"], "depense": int(s["depense"]),
             "projection_fin_de_mois": int(s["projection"]), "niveau": s["niveau"]}
            for s in budget_status(db, user, last, forecast) if s["plafond"]],
        "prevision": {"mois": target, "total": int(forecast.sum()),
                      "par_categorie": {category_label(c): int(v) for c, v in forecast.items() if v > 0}},
        "principaux_commerces_du_dernier_mois": [
            {"commerce": k, "categorie": category_label(c), "montant": int(s), "operations": n} for k, c, s, n in top],
    }
