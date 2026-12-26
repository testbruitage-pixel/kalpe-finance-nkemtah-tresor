from __future__ import annotations

import json
import uuid
from datetime import date, datetime

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app import services
from app.core.textnorm import CATEGORIES, CATEGORIES_DEPENSE
from app.models import AssistantAction, Transaction, User
from app.ui import fcfa

FULL_LISTING_MAX = 400
SEARCH_MAX = 200

CATEGORY_ENUM = {"type": "string", "enum": CATEGORIES}
DATE = {"type": "string", "description": "AAAA-MM-JJ"}

TOOLS = [
    {"type": "function", "function": {
        "name": "chercher_transactions",
        "description": "Cherche dans TOUTES les transactions de l'utilisateur (filtres combinables). "
                       "Renvoie les lignes, leur nombre et leur total.",
        "parameters": {"type": "object", "properties": {
            "texte": {"type": "string", "description": "mot du libellé ou du commerce"},
            "categorie": CATEGORY_ENUM,
            "date_debut": DATE, "date_fin": DATE,
            "sens": {"type": "string", "enum": ["debit", "credit"]},
            "montant_min": {"type": "integer"}, "montant_max": {"type": "integer"},
            "tri": {"type": "string", "enum": ["date_desc", "date_asc", "montant_desc", "montant_asc"]},
            "limite": {"type": "integer", "description": f"1 à {SEARCH_MAX}"},
        }}}},
    {"type": "function", "function": {
        "name": "statistiques",
        "description": "Totaux regroupés par mois, par catégorie ou par commerce sur une période.",
        "parameters": {"type": "object", "properties": {
            "regrouper_par": {"type": "string", "enum": ["mois", "categorie", "commerce"]},
            "date_debut": DATE, "date_fin": DATE, "categorie": CATEGORY_ENUM,
            "sens": {"type": "string", "enum": ["debit", "credit"]},
        }, "required": ["regrouper_par"]}}},
    {"type": "function", "function": {
        "name": "proposer_ajout",
        "description": "Propose d'ajouter une opération (dépense ou revenu). Rien n'est enregistré "
                       "tant que l'utilisateur n'a pas cliqué sur Confirmer.",
        "parameters": {"type": "object", "properties": {
            "date": DATE, "libelle": {"type": "string"}, "montant": {"type": "integer"},
            "sens": {"type": "string", "enum": ["debit", "credit"]},
            "categorie": {**CATEGORY_ENUM, "description": "facultatif : sinon le modèle la choisit"},
            "source": {"type": "string", "enum": ["Espèces", "Wave", "Orange Money", "Banque"]},
        }, "required": ["date", "libelle", "montant", "sens"]}}},
    {"type": "function", "function": {
        "name": "proposer_modification",
        "description": "Propose de modifier une transaction existante (identifiant obligatoire). "
                       "Exécuté seulement après confirmation.",
        "parameters": {"type": "object", "properties": {
            "transaction_id": {"type": "integer"}, "libelle": {"type": "string"},
            "montant": {"type": "integer"}, "date": DATE, "categorie": CATEGORY_ENUM,
        }, "required": ["transaction_id"]}}},
    {"type": "function", "function": {
        "name": "proposer_suppression",
        "description": "Propose de supprimer une ou plusieurs transactions. Exécuté seulement après confirmation.",
        "parameters": {"type": "object", "properties": {
            "transaction_ids": {"type": "array", "items": {"type": "integer"}, "maxItems": 50},
        }, "required": ["transaction_ids"]}}},
    {"type": "function", "function": {
        "name": "proposer_plafond",
        "description": "Propose de fixer (ou supprimer avec 0) le plafond mensuel d'une catégorie de dépense.",
        "parameters": {"type": "object", "properties": {
            "categorie": {"type": "string", "enum": CATEGORIES_DEPENSE}, "montant": {"type": "integer"},
        }, "required": ["categorie", "montant"]}}},
]


def parse_day(value: str | None) -> date | None:
    if not value:
        return None
    return datetime.strptime(value[:10], "%Y-%m-%d").date()


def require_day(value: str | None) -> date:
    day = parse_day(value)
    if day is None:
        raise ValueError("date obligatoire (AAAA-MM-JJ)")
    return day


def tx_row(t: Transaction) -> dict:
    return {"id": t.id, "date": t.date_heure.strftime("%Y-%m-%d %H:%M"), "libelle": t.libelle,
            "montant": t.montant_fcfa, "sens": t.sens, "categorie": t.categorie, "source": t.source}


def tx_text(t: Transaction) -> str:
    signe = "-" if t.sens == "debit" else "+"
    return (f"n°{t.id} du {t.date_heure:%d/%m/%Y} « {t.libelle} » {signe}{fcfa(t.montant_fcfa)} "
            f"({services.category_label(t.categorie)})")


def full_listing(db: Session, user: User) -> tuple[str, int]:
    total = db.execute(select(func.count()).select_from(Transaction).where(Transaction.user_id == user.id)).scalar_one()
    rows = db.execute(select(Transaction).where(Transaction.user_id == user.id)
                      .order_by(Transaction.date_heure.desc(), Transaction.id.desc()).limit(FULL_LISTING_MAX)).scalars()
    lines = ["id|date|libelle|montant|sens|categorie|source"]
    lines += [f"{t.id}|{t.date_heure:%Y-%m-%d}|{t.libelle}|{t.montant_fcfa}|{'D' if t.sens == 'debit' else 'C'}|"
              f"{t.categorie}|{t.source}" for t in rows]
    return "\n".join(lines), total


def system_prompt(db: Session, user: User) -> str:
    listing, total = full_listing(db, user)
    shown = min(total, FULL_LISTING_MAX)
    coverage = ("toutes les transactions" if total <= FULL_LISTING_MAX else
                f"les {shown} plus récentes sur {total} : utilisez chercher_transactions pour les autres")
    categories = ", ".join(f"{c} = {services.category_label(c)}" for c in CATEGORIES)
    return f"""Vous êtes l'assistant de Kalpé Finance, application de suivi budgétaire d'un jeune actif au Sénégal \
(Wave, Orange Money, banque, espèces). Nous sommes le {date.today():%d/%m/%Y}.

Règles :
- Vouvoyez l'utilisateur, en français correct avec accents, sans émoji ni Markdown (la réponse peut être lue à voix haute).
- Soyez bref : 1 à 5 phrases ou une courte liste avec des tirets. Montants écrits « 12 500 F ».
- Répondez à toute question sur ses finances à partir des données ci-dessous ; calculez vous-même \
sommes, moyennes, comparaisons. Pour un total, un maximum ou un classement sur beaucoup de lignes, préférez un seul appel bien filtré à chercher_transactions ou statistiques (plusieurs appels peuvent partir dans le même tour). N'appelez pas d'outil si la réponse se lit directement dans les données ci-dessous.
- Pour ajouter, modifier, supprimer une opération ou changer un plafond, appelez l'outil proposer_* \
correspondant : l'action n'est exécutée qu'après un clic de l'utilisateur sur Confirmer. Dites-le-lui, \
sans jamais affirmer que c'est déjà fait ; une phrase courte suffit, le détail s'affiche dans une carte. Avant de proposer une modification ou suppression, \
identifiez la bonne transaction par son id.
- Les questions générales sur le budget et l'épargne sont permises ; jamais de conseil de placement, \
de crédit ou d'investissement.

Catégories : {categories}.

Résumé chiffré : {json.dumps(services.assistant_context(db, user), ensure_ascii=False)}

Transactions ({coverage}) :
{listing}"""


class Toolbox:
    def __init__(self, db: Session, user: User):
        self.db = db
        self.user = user
        self.actions: list[AssistantAction] = []

    def run(self, name: str, args: dict) -> dict:
        handler = getattr(self, "tool_" + name, None)
        if handler is None:
            return {"erreur": f"outil inconnu : {name}"}
        try:
            return handler(**args)
        except (TypeError, ValueError) as exc:
            return {"erreur": str(exc)}

    def _query(self, texte=None, categorie=None, date_debut=None, date_fin=None, sens=None,
               montant_min=None, montant_max=None):
        q = select(Transaction).where(Transaction.user_id == self.user.id)
        if texte:
            like = f"%{texte.strip()}%"
            q = q.where(or_(Transaction.libelle.ilike(like), Transaction.cle_commerce.ilike(like)))
        if categorie:
            q = q.where(Transaction.categorie == categorie)
        if (d := parse_day(date_debut)) is not None:
            q = q.where(Transaction.date_heure >= d)
        if (d := parse_day(date_fin)) is not None:
            q = q.where(Transaction.date_heure < datetime.combine(d, datetime.max.time()))
        if sens:
            q = q.where(Transaction.sens == sens)
        if montant_min is not None:
            q = q.where(Transaction.montant_fcfa >= int(montant_min))
        if montant_max is not None:
            q = q.where(Transaction.montant_fcfa <= int(montant_max))
        return q

    def tool_chercher_transactions(self, tri="date_desc", limite=50, **filters) -> dict:
        q = self._query(**filters)
        sub = q.subquery()
        count, total = self.db.execute(select(func.count(), func.coalesce(func.sum(sub.c.montant_fcfa), 0))).one()
        order = {"date_desc": Transaction.date_heure.desc(), "date_asc": Transaction.date_heure.asc(),
                 "montant_desc": Transaction.montant_fcfa.desc(), "montant_asc": Transaction.montant_fcfa.asc()}
        rows = self.db.execute(q.order_by(order.get(tri, Transaction.date_heure.desc()))
                               .limit(max(1, min(int(limite), SEARCH_MAX)))).scalars()
        return {"nombre": count, "total_fcfa": int(total), "lignes": [tx_row(t) for t in rows]}

    def tool_statistiques(self, regrouper_par, **filters) -> dict:
        sub = self._query(**filters).subquery()
        key = {"mois": func.to_char(sub.c.date_heure, "YYYY-MM"), "categorie": sub.c.categorie,
               "commerce": sub.c.cle_commerce}[regrouper_par]
        rows = self.db.execute(select(key, func.count(), func.sum(sub.c.montant_fcfa)).group_by(key)
                               .order_by(func.sum(sub.c.montant_fcfa).desc()).limit(60)).all()
        return {"groupes": [{"cle": k, "operations": n, "total_fcfa": int(s)} for k, n, s in rows]}

    def _own(self, transaction_id) -> Transaction:
        tx = services.get_user_transaction(self.db, self.user, int(transaction_id))
        if tx is None:
            raise ValueError(f"transaction {transaction_id} introuvable pour cet utilisateur")
        return tx

    def _propose(self, kind: str, data: dict, summary: str) -> dict:
        action = AssistantAction(id=uuid.uuid4().hex, user_id=self.user.id, type=kind, donnees=data,
                                 resume=summary[:500])
        self.db.add(action)
        self.db.commit()
        self.actions.append(action)
        return {"statut": "proposée, en attente du clic Confirmer de l'utilisateur", "resume": summary}

    def tool_proposer_ajout(self, date, libelle, montant, sens, categorie=None, source="Espèces") -> dict:
        day = require_day(date)
        if int(montant) <= 0:
            raise ValueError("le montant doit être positif")
        if categorie is not None and categorie not in CATEGORIES:
            raise ValueError("catégorie inconnue")
        data = {"date": day.isoformat(), "libelle": libelle.strip()[:255], "montant": int(montant), "sens": sens,
                "categorie": categorie, "source": source}
        kind = "une dépense" if sens == "debit" else "un revenu"
        cat = f", catégorie {services.category_label(categorie)}" if categorie else ", catégorie choisie par le modèle"
        return self._propose("ajout", data, f"Ajouter {kind} « {data['libelle']} » de {fcfa(data['montant'])} "
                                            f"le {day:%d/%m/%Y} ({source}{cat})")

    def tool_proposer_modification(self, transaction_id, libelle=None, montant=None, date=None, categorie=None) -> dict:
        tx = self._own(transaction_id)
        changes, parts = {}, []
        if libelle:
            changes["libelle"] = libelle.strip()[:255]
            parts.append(f"libellé « {changes['libelle']} »")
        if montant is not None:
            if int(montant) <= 0:
                raise ValueError("le montant doit être positif")
            changes["montant"] = int(montant)
            parts.append(f"montant {fcfa(changes['montant'])}")
        if date:
            day = require_day(date)
            changes["date"] = day.isoformat()
            parts.append(f"date {day:%d/%m/%Y}")
        if categorie:
            if categorie not in CATEGORIES:
                raise ValueError("catégorie inconnue")
            changes["categorie"] = categorie
            parts.append(f"catégorie {services.category_label(categorie)}")
        if not changes:
            raise ValueError("aucune modification demandée")
        return self._propose("modification", {"transaction_id": tx.id, **changes},
                             f"Modifier {tx_text(tx)} : " + ", ".join(parts))

    def tool_proposer_suppression(self, transaction_ids) -> dict:
        txs = [self._own(i) for i in dict.fromkeys(transaction_ids)]
        if not txs:
            raise ValueError("aucune transaction indiquée")
        label = tx_text(txs[0]) if len(txs) == 1 else f"{len(txs)} opérations (total {fcfa(sum(t.montant_fcfa for t in txs))})"
        return self._propose("suppression", {"transaction_ids": [t.id for t in txs]}, f"Supprimer {label}")

    def tool_proposer_plafond(self, categorie, montant) -> dict:
        if categorie not in CATEGORIES_DEPENSE:
            raise ValueError("catégorie de dépense inconnue")
        montant = max(0, int(montant))
        text = (f"Fixer le plafond {services.category_label(categorie)} à {fcfa(montant)} par mois" if montant
                else f"Supprimer le plafond {services.category_label(categorie)}")
        return self._propose("plafond", {"categorie": categorie, "montant": montant}, text)


def execute_action(db: Session, user: User, action: AssistantAction) -> str:
    data = action.donnees
    if action.type == "ajout":
        when = datetime.combine(date.fromisoformat(data["date"]), datetime.min.time().replace(hour=12))
        tx = services.add_manual_transaction(db, user, when, data["libelle"], data["montant"], data["sens"],
                                             data.get("categorie"), data.get("source") or "Espèces")
        return f"Opération ajoutée (n°{tx.id}, catégorie {services.category_label(tx.categorie)})."
    if action.type == "modification":
        tx = services.get_user_transaction(db, user, data["transaction_id"])
        if tx is None:
            raise ValueError("Cette transaction n'existe plus.")
        when = (datetime.combine(date.fromisoformat(data["date"]), tx.date_heure.time())
                if data.get("date") else None)
        services.update_transaction(db, user, tx, data.get("libelle"), data.get("montant"), when, data.get("categorie"))
        return f"Transaction n°{tx.id} modifiée."
    if action.type == "suppression":
        txs = [services.get_user_transaction(db, user, i) for i in data["transaction_ids"]]
        txs = [t for t in txs if t is not None]
        for t in txs:
            db.delete(t)
        db.commit()
        return f"{len(txs)} opération(s) supprimée(s)."
    if action.type == "plafond":
        services.set_budget(db, user, data["categorie"], data["montant"] or None)
        return "Plafond enregistré."
    raise ValueError("Action inconnue")


def closing_message(results: list[tuple[str, dict]]) -> str | None:
    if not results or not all(name.startswith("proposer_") and "erreur" not in r for name, r in results):
        return None
    lines = [r["resume"] for _, r in results]
    intro = "Je vous propose l'action suivante" if len(lines) == 1 else "Je vous propose les actions suivantes"
    return f"{intro} : " + " ; ".join(lines) + ". Rien n'est fait tant que vous n'avez pas cliqué sur Confirmer."
