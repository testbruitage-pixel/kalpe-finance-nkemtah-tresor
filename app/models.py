from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    JSON, CheckConstraint, DateTime, Float, ForeignKey, Index, Integer, String, Text,
    UniqueConstraint, func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


class Category(Base):
    __tablename__ = "categories"

    code: Mapped[str] = mapped_column(String(10), primary_key=True)
    libelle: Mapped[str] = mapped_column(String(60))
    type: Mapped[str] = mapped_column(String(10))

    __table_args__ = (CheckConstraint("type IN ('depense', 'neutre', 'revenu')", name="ck_categorie_type"),)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    nom: Mapped[str] = mapped_column(String(100))
    password_hash: Mapped[str] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class StatementImport(Base):
    __tablename__ = "imports"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    fichier: Mapped[str] = mapped_column(String(255))
    format: Mapped[str] = mapped_column(String(20))
    lignes_lues: Mapped[int] = mapped_column(Integer, default=0)
    lignes_importees: Mapped[int] = mapped_column(Integer, default=0)
    lignes_doublons: Mapped[int] = mapped_column(Integer, default=0)
    lignes_rejetees: Mapped[int] = mapped_column(Integer, default=0)
    duree_ms: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    rejets: Mapped[list[ImportReject]] = relationship(back_populates="import_", cascade="all, delete-orphan",
                                                      order_by="ImportReject.ligne")


class ImportReject(Base):
    __tablename__ = "import_rejets"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    import_id: Mapped[int] = mapped_column(ForeignKey("imports.id", ondelete="CASCADE"), index=True)
    ligne: Mapped[int] = mapped_column(Integer)
    contenu: Mapped[str] = mapped_column(Text)
    motif: Mapped[str] = mapped_column(String(255))

    import_: Mapped[StatementImport] = relationship(back_populates="rejets")


class Transaction(Base):
    __tablename__ = "transactions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    import_id: Mapped[int | None] = mapped_column(ForeignKey("imports.id", ondelete="SET NULL"), nullable=True)
    empreinte: Mapped[str] = mapped_column(String(64))
    reference: Mapped[str | None] = mapped_column(String(40), nullable=True)
    date_heure: Mapped[datetime] = mapped_column(DateTime)
    source: Mapped[str] = mapped_column(String(20))
    type_operation: Mapped[str] = mapped_column(String(30))
    libelle: Mapped[str] = mapped_column(String(255))
    cle_commerce: Mapped[str] = mapped_column(String(255), index=True)
    montant_fcfa: Mapped[int] = mapped_column(Integer)
    sens: Mapped[str] = mapped_column(String(6))
    categorie: Mapped[str] = mapped_column(ForeignKey("categories.code"))
    confiance: Mapped[float] = mapped_column(Float)
    origine_categorie: Mapped[str] = mapped_column(String(12), default="modele")

    __table_args__ = (
        UniqueConstraint("user_id", "empreinte", name="uq_transaction_user_empreinte"),
        Index("ix_transactions_user_date", "user_id", "date_heure"),
        CheckConstraint("montant_fcfa > 0", name="ck_montant_positif"),
        CheckConstraint("sens IN ('debit', 'credit')", name="ck_sens"),
        CheckConstraint("confiance >= 0 AND confiance <= 1", name="ck_confiance"),
    )


class Correction(Base):
    __tablename__ = "corrections"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    transaction_id: Mapped[int | None] = mapped_column(ForeignKey("transactions.id", ondelete="SET NULL"),
                                                       nullable=True)
    cle_commerce: Mapped[str] = mapped_column(String(255))
    libelle: Mapped[str] = mapped_column(String(255))
    categorie_initiale: Mapped[str] = mapped_column(ForeignKey("categories.code"))
    categorie_corrigee: Mapped[str] = mapped_column(ForeignKey("categories.code"))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    __table_args__ = (Index("ix_corrections_user_commerce", "user_id", "cle_commerce"),)


class Budget(Base):
    __tablename__ = "budgets"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    categorie: Mapped[str] = mapped_column(ForeignKey("categories.code"))
    plafond_fcfa: Mapped[int] = mapped_column(Integer)

    __table_args__ = (
        UniqueConstraint("user_id", "categorie", name="uq_budget_user_categorie"),
        CheckConstraint("plafond_fcfa > 0", name="ck_plafond_positif"),
    )


class AssistantAction(Base):
    __tablename__ = "assistant_actions"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    type: Mapped[str] = mapped_column(String(20))
    donnees: Mapped[dict] = mapped_column(JSON)
    resume: Mapped[str] = mapped_column(String(500))
    statut: Mapped[str] = mapped_column(String(12), default="en_attente")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    __table_args__ = (
        CheckConstraint("type IN ('ajout', 'modification', 'suppression', 'plafond')", name="ck_action_type"),
        CheckConstraint("statut IN ('en_attente', 'confirmee', 'annulee')", name="ck_action_statut"),
    )
