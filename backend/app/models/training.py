"""Formations : demandes, programmes, progression et preuves d'étape."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import (
    Base,
    JSONType,
    TenantMixin,
    TimestampMixin,
    UUIDPrimaryKeyMixin,
    enum_type,
)
from app.models.enums import ProgramOrigin, TrainingFormat, TrainingRequestStatus


class TrainingRequest(Base, UUIDPrimaryKeyMixin, TimestampMixin, TenantMixin):
    """Demande de formation adossée à un écart, décidée par un superviseur."""

    __tablename__ = "training_requests"
    __table_args__ = (
        CheckConstraint("estimated_hours >= 0", name="estimated_hours_positive"),
        # Un écart porte une seule demande active : une nouvelle tentative est
        # possible après un rejet, une remédiation ou un parcours annulé.
        Index(
            "uq_training_requests_gap_id_active",
            "gap_id",
            unique=True,
            postgresql_where=text(
                "status IN ('PENDING', 'APPROVED', 'CHANGES_REQUESTED', 'IN_PROGRESS')"
            ),
        ),
    )

    employee_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    gap_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("skill_gaps.id", ondelete="CASCADE"), nullable=False
    )
    format: Mapped[TrainingFormat] = mapped_column(
        enum_type(TrainingFormat, "training_format"), nullable=False
    )
    status: Mapped[TrainingRequestStatus] = mapped_column(
        enum_type(TrainingRequestStatus, "training_request_status"),
        nullable=False,
        default=TrainingRequestStatus.PENDING,
        index=True,
    )
    justification: Mapped[str | None] = mapped_column(Text, nullable=True)
    estimated_hours: Mapped[float] = mapped_column(Float, nullable=False, default=0)
    supervisor_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    supervisor_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    modifications: Mapped[list[Any]] = mapped_column(JSONType, nullable=False, default=list)
    requested_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Dernière épreuve passée pour cette demande, puis certificat délivré.
    # `certificate_id` non nul ferme la boucle : aucune nouvelle évaluation
    # n'est ouverte sur cette formation.
    #
    # Les deux clés étrangères referment un cycle volontaire (la demande porte
    # l'épreuve, l'épreuve porte la demande). Elles sont créées en `ALTER
    # TABLE` après les tables : le schéma reste créable dans les deux ordres,
    # et PostgreSQL accepte le cycle puisque les deux colonnes sont
    # nullables et `ON DELETE SET NULL`.
    evaluation_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("evaluations.id", ondelete="SET NULL", use_alter=True),
        nullable=True,
        index=True,
    )
    certificate_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("certificates.id", ondelete="SET NULL", use_alter=True),
        nullable=True,
        index=True,
    )


class Program(Base, UUIDPrimaryKeyMixin, TimestampMixin, TenantMixin):
    """Parcours généré : contenu complet du format, seuil et durée."""

    __tablename__ = "programs"
    __table_args__ = (
        UniqueConstraint("request_id", name="uq_programs_request_id"),
        CheckConstraint("pass_score BETWEEN 0 AND 100", name="pass_score_range"),
        CheckConstraint("duration_minutes > 0", name="duration_positive"),
    )

    request_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("training_requests.id", ondelete="CASCADE"), nullable=False
    )
    format: Mapped[TrainingFormat] = mapped_column(
        enum_type(TrainingFormat, "program_format"), nullable=False
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    content: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False, default=dict)
    # Seuil propre au programme : 75/100 en démonstration, jamais codé en dur.
    pass_score: Mapped[int] = mapped_column(
        SmallInteger, nullable=False, default=75, server_default="75"
    )
    duration_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=60)
    completion: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False, default=dict)
    version: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=1)
    # Origine du parcours : les règles du serveur, ou une composition
    # proposée par un agent puis validée par le serveur. Cette valeur est
    # **décidée par le serveur** : elle n'est jamais recopiée depuis la
    # sortie du modèle.
    origin: Mapped[ProgramOrigin] = mapped_column(
        enum_type(ProgramOrigin, "program_origin"),
        nullable=False,
        default=ProgramOrigin.DETERMINISTE,
        server_default=ProgramOrigin.DETERMINISTE.value,
        comment="Origine du parcours : règles du serveur ou composition par un agent",
    )
    # Exécution d'agent qui a produit ce parcours. Elle est **effacée** si
    # la trace d'exécution disparaît : le parcours, lui, reste valide.
    generator_run_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("agent_runs.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
        comment="Exécution d'agent ayant composé le parcours",
    )


class TrainingProgress(Base, UUIDPrimaryKeyMixin, TimestampMixin, TenantMixin):
    """Progression réelle du collaborateur sur un parcours."""

    __tablename__ = "training_progress"
    __table_args__ = (
        UniqueConstraint("request_id", name="uq_training_progress_request_id"),
        CheckConstraint("percent BETWEEN 0 AND 100", name="percent_range"),
    )

    request_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("training_requests.id", ondelete="CASCADE"), nullable=False
    )
    employee_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    percent: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0)
    current_unit_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    units: Mapped[list[Any]] = mapped_column(JSONType, nullable=False, default=list)
    notes: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False, default=dict)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class TutorTurn(Base, UUIDPrimaryKeyMixin, TimestampMixin, TenantMixin):
    """Tour de conversation du tuteur IA, conservé côté serveur.

    Le tuteur est une **conversation réelle** : elle doit survivre à un
    rechargement de page, à un changement de poste, à un redémarrage du
    worker. C'est pourquoi chaque tour est une ligne en base, et non un
    état porté par le navigateur.

    Deux tours de roles distincts sont conservés :

    - `COLLABORATEUR` : ce que le collaborateur a répondu ;
    - `TUTEUR` : ce que le tuteur a produit, avec l'exécution d'agent qui
      l'a produit.

    La conversation est **rattachée à une unité** : c'est elle qui donne
    au tuteur le contexte de la leçon qu'il doit expliquer. Reprendre une
    formation, c'est donc reprendre la conversation exactement là où elle
    s'était arrêtée.
    """

    __tablename__ = "tutor_turns"
    __table_args__ = (
        CheckConstraint("role IN ('COLLABORATEUR', 'TUTEUR')", name="tutor_turn_role"),
        Index("ix_tutor_turns_request_unit", "request_id", "unit_id"),
        # L'ordre de la conversation est **garanti par le schéma** : deux
        # tours écrits dans la même transaction portent la même date, et
        # l'identifiant — un UUID aléatoire — ne peut pas servir de
        #tie-breaker. Le rang est donc explicite, et unique dans la
        # conversation.
        Index(
            "uq_tutor_turns_request_unit_sequence",
            "request_id",
            "unit_id",
            "sequence",
            unique=True,
        ),
    )

    request_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("training_requests.id", ondelete="CASCADE"), nullable=False, index=True
    )
    employee_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    #: Unité de formation concernée : le tuteur parle de ce contenu-là.
    unit_id: Mapped[str] = mapped_column(String(128), nullable=False)
    #: Rang du tour dans la conversation, à partir de 1.
    #:
    #: C'est lui qui porte l'**ordre** de la conversation : la date de
    #: création est celle de la transaction, et deux tours écrits dans la
    #: même transaction la partagent.
    sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    #: `COLLABORATEUR` ou `TUTEUR`.
    role: Mapped[str] = mapped_column(String(20), nullable=False)
    #: Contenu du tour : la question, la réponse, l'explication.
    contenu: Mapped[str] = mapped_column(Text, nullable=False)
    #: Indices proposés par le tuteur, s'il y en a eu.
    indices: Mapped[list[Any]] = mapped_column(JSONType, nullable=False, default=list)
    #: Exercice supplémentaire proposé, s'il y en a eu un.
    exercice_supplementaire: Mapped[dict[str, Any] | None] = mapped_column(
        JSONType,
        nullable=True,
        comment="Exercice supplémentaire proposé par le tuteur",
    )
    #: Signal de compréhension produit par le tuteur. Il **n'est pas** un
    #: niveau de compétence : le serveur ne s'en sert que pour piloter la
    #: progression du parcours.
    comprehension: Mapped[str | None] = mapped_column(
        String(20),
        nullable=True,
        comment="Signal de compréhension produit par le tuteur (jamais un niveau)",
    )
    #: Exécution d'agent ayant produit ce tour.
    agent_run_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("agent_runs.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
        comment="Exécution d'agent ayant produit ce tour",
    )


class StepEvidence(Base, UUIDPrimaryKeyMixin, TenantMixin):
    """Preuve vérifiée d'une unité de formation."""
    __tablename__ = "step_evidence"

    request_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("training_requests.id", ondelete="CASCADE"), nullable=False, index=True
    )
    employee_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    unit_id: Mapped[str] = mapped_column(String(128), nullable=False)
    verification: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False, default=dict)
    verified: Mapped[bool] = mapped_column(nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
