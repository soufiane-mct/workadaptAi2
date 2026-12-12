"""Notifications, journal d'audit, KPI et veille technologique."""

from datetime import datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Float,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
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
    """Signal de veille rattaché à un collaborateur."""

    __tablename__ = "tech_signals"
    __table_args__ = (CheckConstraint("relevance BETWEEN 0 AND 1", name="relevance_range"),)

    employee_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    source: Mapped[str | None] = mapped_column(String(160), nullable=True)
    url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    relevance: Mapped[float] = mapped_column(Float, nullable=False, default=0.5)
    detected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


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
