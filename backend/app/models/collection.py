"""Collecte permanente : exécutions, événements et sources autorisées."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    SmallInteger,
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
from app.models.enums import (
    CollectionEventType,
    CollectionRunKind,
    CollectionRunStatus,
    CollectionSource,
    DataSourceStatus,
)


class CollectionRun(Base, UUIDPrimaryKeyMixin, TimestampMixin, TenantMixin):
    """Une exécution de collecte, initiale ou quotidienne, jamais masquée."""

    __tablename__ = "collection_runs"
    __table_args__ = (CheckConstraint("events_count >= 0", name="events_count_positive"),)

    employee_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    kind: Mapped[CollectionRunKind] = mapped_column(
        enum_type(CollectionRunKind, "collection_run_kind"),
        nullable=False,
        default=CollectionRunKind.DAILY,
    )
    status: Mapped[CollectionRunStatus] = mapped_column(
        enum_type(CollectionRunStatus, "collection_run_status"), nullable=False
    )
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    events_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    new_gaps: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0)
    sources_used: Mapped[list[Any]] = mapped_column(JSONType, nullable=False, default=list)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)


class CollectionEvent(Base, UUIDPrimaryKeyMixin, TenantMixin):
    """Événement collecté.

    `event_id` est la clé de déduplication **du collaborateur**. Le collecteur
    la calcule à partir du seul contenu du fait observé (application, titre,
    instant de début) : ni le poste, ni la personne n'y figurent. Deux
    collaborateurs peuvent donc produire le même `event_id` pour deux faits
    réellement distincts — les contraindre globalement les rendait
    mutuellement exclusifs, et le second perdait toutes ses observations.

    La contrainte porte donc sur le couple (`employee_id`, `event_id`) : un
    fait reste unique pour un collaborateur donné, et le reste pour les
    autres. Le poste de rattachement est déjà garanti par le service
    d'ingestion, qui refuse un lot dont le `device_id` ne correspond pas au
    poste enregistré.
    """

    __tablename__ = "collection_events"
    __table_args__ = (
        UniqueConstraint(
            "organization_id",
            "employee_id",
            "event_id",
            name="uq_collection_events_employee_event_id",
        ),
    )

    employee_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    event_id: Mapped[str] = mapped_column(String(128), nullable=False)
    run_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("collection_runs.id", ondelete="SET NULL"), nullable=True, index=True
    )
    source: Mapped[CollectionSource] = mapped_column(
        enum_type(CollectionSource, "collection_event_source"), nullable=False
    )
    event_type: Mapped[CollectionEventType] = mapped_column(
        enum_type(CollectionEventType, "collection_event_type"), nullable=False
    )
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
    label: Mapped[str] = mapped_column(String(255), nullable=False)
    detail: Mapped[str | None] = mapped_column(Text, nullable=True)
    skill_codes: Mapped[list[Any]] = mapped_column(JSONType, nullable=False, default=list)
    observed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    confidence: Mapped[float] = mapped_column(Float, nullable=False, default=0.5)
    proof: Mapped[str | None] = mapped_column(Text, nullable=True)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False, default=dict)
    ingested_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class CollectorState(Base, UUIDPrimaryKeyMixin, TimestampMixin, TenantMixin):
    """État du collecteur local ActivityWatch pour un collaborateur.

    Une seule ligne par collaborateur : elle dit si la collecte est active,
    quand elle a été démarrée ou arrêtée, et le dernier résultat de
    synchronisation. Le serveur reste l'autorité : la ligne ne contient
    aucun jeton de synchronisation et aucun relevé brut.
    """

    __tablename__ = "collector_states"
    __table_args__ = (
        UniqueConstraint(
            "organization_id",
            "employee_id",
            name="uq_collector_states_employee",
        ),
    )

    employee_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    device_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    stopped_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_attempt_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_sync_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)


class DataSource(Base, UUIDPrimaryKeyMixin, TimestampMixin, TenantMixin):
    """État d'une source de collecte pour un collaborateur donné."""

    __tablename__ = "data_sources"
    __table_args__ = (
        UniqueConstraint(
            "organization_id", "employee_id", "code", name="uq_data_sources_owner_code"
        ),
    )

    employee_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    code: Mapped[CollectionSource] = mapped_column(
        enum_type(CollectionSource, "data_source_code"), nullable=False
    )
    label: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[DataSourceStatus] = mapped_column(
        enum_type(DataSourceStatus, "data_source_status"),
        nullable=False,
        default=DataSourceStatus.NOT_CONNECTED,
    )
    last_sync: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    records: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
