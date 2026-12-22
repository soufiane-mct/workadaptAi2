"""Contrats de collecte : appareil, lot d'événements et restitution."""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import CollectionEventType, CollectionRunStatus, CollectionSource


class DeviceRegistration(BaseModel):
    """Enregistrement d'un poste émetteur."""

    model_config = ConfigDict(str_strip_whitespace=True)

    device_id: str = Field(min_length=4, max_length=128)
    label: str | None = Field(default=None, max_length=160)
    platform: str | None = Field(default=None, max_length=64)


class DeviceOut(BaseModel):
    """Appareil autorisé, sans son jeton de synchronisation."""

    id: UUID
    device_id: str
    label: str | None
    platform: str | None
    last_seen_at: datetime | None


class DeviceWithToken(DeviceOut):
    """Appareil et jeton de synchronisation : le jeton n'est renvoyé qu'une fois."""

    sync_token: str


class CollectorEvent(BaseModel):
    """Événement produit par le collecteur local (schéma de données v3).

    Les champs inconnus sont conservés : le serveur doit pouvoir restituer la
    trace complète d'une observation, même si le collecteur évolue.
    """

    model_config = ConfigDict(extra="allow", populate_by_name=True)

    event_id: str = Field(min_length=8, max_length=128)
    source: str = "workadapt_agent"
    schema_version: int = 3
    device_id: str = Field(min_length=1, max_length=128)
    event_type: str = Field(min_length=1, max_length=64)
    event_start: datetime
    event_end: datetime | None = None
    timestamp: datetime | None = None
    duration_seconds: float | None = None
    activity_status: str | None = None
    app: dict[str, Any] | None = None
    document: dict[str, Any] | None = None
    work_context: dict[str, Any] | None = None
    programming_language: str | None = None
    context: dict[str, Any] | None = None
    data: dict[str, Any] | None = None
    role: dict[str, Any] | None = None


class IngestionBatch(BaseModel):
    """Lot d'événements transmis par le collecteur."""

    model_config = ConfigDict(extra="allow")

    schema_version: int = 3
    events: list[CollectorEvent] = Field(default_factory=list)


class IngestionReportOut(BaseModel):
    """Compte rendu d'une ingestion."""

    run_id: UUID
    received: int
    accepted: int
    duplicates: int
    rejected: int
    reasons: list[str] = Field(default_factory=list)


class CollectorStatusOut(BaseModel):
    """État du collecteur ActivityWatch du collaborateur connecté."""

    active: bool
    available: bool
    consent: bool
    started_at: datetime | None = None
    stopped_at: datetime | None = None
    last_attempt_at: datetime | None = None
    last_sync_at: datetime | None = None
    last_error: str | None = None
    device_id: str | None = None


class CollectorSyncOut(CollectorStatusOut):
    """Compte rendu d'une synchronisation du collecteur."""

    received: int = 0
    accepted: int = 0
    duplicates: int = 0
    rejected: int = 0
    run_id: UUID | None = None
    message: str = ""


class CollectionEventOut(BaseModel):
    """Observation présentée au collaborateur."""

    id: str
    at: datetime
    source: CollectionSource
    type: CollectionEventType
    label: str
    detail: str
    skill_codes: list[str] = Field(default_factory=list)
    observed: bool
    confidence: float
    proof: str


class CollectionRunOut(BaseModel):
    """Exécution de collecte, jamais masquée même en cas d'échec."""

    id: UUID
    kind: str
    status: CollectionRunStatus
    started_at: datetime
    finished_at: datetime | None
    events_count: int
    new_gaps: int
    sources_used: list[str] = Field(default_factory=list)
    error: str | None


class DataSourceOut(BaseModel):
    """État d'une source de collecte."""

    code: CollectionSource
    label: str
    description: str | None
    status: str
    last_sync: datetime | None
    records: int


class PlatformDataSourceOut(BaseModel):
    """État agrégé d'une source de collecte à l'échelle de la plateforme.

    La vue d'administration est **technique** : elle décrit l'infrastructure
    de collecte sans livrer l'activité d'un collaborateur. Aucun nom, aucune
    trace nominative : seulement l'état, le nombre d'équipements et le volume
    agrégé.
    """

    code: CollectionSource
    label: str
    description: str | None
    status: str
    last_sync: datetime | None
    records: int
    owners: int
