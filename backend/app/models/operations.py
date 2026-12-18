"""Notifications, journal d'audit, KPI et veille technologique."""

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
from app.models.enums import AppNotificationType


class Notification(Base, UUIDPrimaryKeyMixin, TenantMixin):
    """Notification destinée à un collaborateur ou à un ensemble de rôles."""

    __tablename__ = "notifications"

    employee_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    type: Mapped[AppNotificationType] = mapped_column(
        enum_type(AppNotificationType, "notification_type"), nullable=False
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    link: Mapped[str | None] = mapped_column(String(255), nullable=True)
    audience: Mapped[list[Any]] = mapped_column(JSONType, nullable=False, default=list)
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class AuditEntry(Base, UUIDPrimaryKeyMixin, TenantMixin):
    """Toute décision sensible est traçable, avec acteur, cible et détail."""

    __tablename__ = "audit_entries"

    actor: Mapped[str] = mapped_column(String(160), nullable=False)
    action: Mapped[str] = mapped_column(String(160), nullable=False)
    target: Mapped[str] = mapped_column(String(160), nullable=False, index=True)
    detail: Mapped[str] = mapped_column(Text, nullable=False)
    employee_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    ip: Mapped[str | None] = mapped_column(String(64), nullable=True)
    at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )


class KpiSnapshot(Base, UUIDPrimaryKeyMixin, TenantMixin):
    """Photo horodatée des 13 KPI agrégés, sans donnée nominative."""

    __tablename__ = "kpi_snapshots"

    captured_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )
    payload: Mapped[list[Any]] = mapped_column(JSONType, nullable=False, default=list)


class TechSignal(Base, UUIDPrimaryKeyMixin, TimestampMixin, TenantMixin):
    """Signal de veille rattaché à un collaborateur.

    Un signal n'est **pas** une exigence de marché : c'est la **projection**
    d'une exigence réelle — issue de la veille sourcée — sur les
    compétences que ce collaborateur suit. La provenance est donc
    conservée en entier : l'URL de la source, sa date de publication, sa
    date de consultation, et le lien vers l'exigence qui a produit le
    signal.

    Le signal ne dit **jamais** que le collaborateur maîtrise ou ignore la
    technologie : il dit que le marché l'exige aujourd'hui. Le niveau,
    lui, reste mesuré par l'évaluation.
    """

    __tablename__ = "tech_signals"
    __table_args__ = (
        CheckConstraint("relevance BETWEEN 0 AND 1", name="relevance_range"),
        CheckConstraint(
            "status IN ('NOUVEAU', 'ECARTE', 'PROMU')",
            name="signal_status",
        ),
        CheckConstraint(
            "nature IN ('TECHNOLOGIE', 'CADRE', 'OUTIL', 'PRATIQUE', 'EXIGENCE')",
            name="signal_nature",
        ),
        CheckConstraint(
            "importance IN ('CRITIQUE', 'IMPORTANTE', 'EMERGENTE')",
            name="signal_importance",
        ),
        Index(
            "uq_tech_signals_signal_hash",
            "organization_id",
            "employee_id",
            "signal_hash",
            unique=True,
            postgresql_where=text("signal_hash <> ''"),
        ),
    )

    employee_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    source: Mapped[str | None] = mapped_column(String(160), nullable=True)
    url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    relevance: Mapped[float] = mapped_column(Float, nullable=False, default=0.5)
    detected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    # -- Provenance ---------------------------------------------------------
    #:
    #: Compétence du référentiel que le signal concerne.
    skill_code: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    #: Libellé de la compétence, au moment de la veille.
    competence_label: Mapped[str] = mapped_column(String(160), nullable=False, default="")
    #: Nature de l'exigence : technologie, cadre, outil, pratique, exigence.
    nature: Mapped[str] = mapped_column(
        String(20), nullable=False, default="EXIGENCE", server_default="EXIGENCE"
    )
    #: Degré d'importance selon le marché : critique, importante, émergente.
    importance: Mapped[str] = mapped_column(
        String(20), nullable=False, default="IMPORTANTE", server_default="IMPORTANTE"
    )
    #: Pourquoi cette exigence compte : ce que le collaborateur perd à l'ignorer.
    explicite: Mapped[str] = mapped_column(Text, nullable=False, default="")
    #: Titre de la source.
    source_title: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    #: Date de **publication** de la source.
    source_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    #: Date de **consultation** de la source.
    retrieved_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    #: Exigence de marché à l'origine du signal.
    market_requirement_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("market_requirements.id", ondelete="SET NULL"), nullable=True, index=True
    )
    #: Empreinte du signal : la clé d'idempotence de la projection.
    signal_hash: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    #: Formats de formation recommandés par le serveur pour la compétence.
    suggested_formats: Mapped[list[Any]] = mapped_column(JSONType, nullable=False, default=list)

    # -- Décision du collaborateur ------------------------------------------
    #:
    #: État du signal : `NOUVEAU`, `ECARTE` ou `PROMU`.
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="NOUVEAU", server_default="NOUVEAU"
    )
    #: Date à laquelle le collaborateur a écarté le signal.
    dismissed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class RateLimitCounter(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Compteur de limitation de débit, durable et partagé par le service.

    La table est **globale**, et c'est délibéré : une limitation par
    adresse IP doit s'appliquer **avant** toute session — c'est-à-dire aux
    tentatives de connexion, quand aucune organisation n'est encore connue.
    Un compteur rattaché à une entreprise ne pourrait pas faire son travail.

    Elle ne porte **aucune donnée métier** : une empreinte de l'adresse IP
    (calculée avec une clé secrète du serveur, donc non réversible), le
    nom du périmètre, l'ouverture de la fenêtre et un compteur. Ni nom, ni
    matricule, ni contenu.

    L'incrément est fait en base, en une seule instruction : deux requêtes
    simultanées ne peuvent pas franchir le plafond en se croyant chacune
    sous la limite.
    """

    __tablename__ = "rate_limit_counters"
    __table_args__ = (
        UniqueConstraint(
            "scope",
            "key_hash",
            "window_started_at",
            name="uq_rate_limit_counters_scope_key_window",
        ),
    )

    #: Périmètre compté : `ip`, `ip_auth`, `user` ou `user_day`.
    scope: Mapped[str] = mapped_column(
        String(40),
        nullable=False,
        index=True,
        comment="Perimetre compte : ip, ip_auth, user ou user_day",
    )
    #: Empreinte de la clé comptée (adresse IP ou compte).
    key_hash: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        index=True,
        comment="Empreinte de la cle comptee (adresse IP ou compte)",
    )
    #: Ouverture de la fenêtre de comptage.
    window_started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        index=True,
        comment="Ouverture de la fenetre de comptage",
    )
    #: Nombre d'appels observés dans la fenêtre.
    count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
        comment="Nombre d'appels observes dans la fenetre",
    )
