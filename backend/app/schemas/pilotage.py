"""Contrats du pilotage : notifications, journal d'audit, agrégats RH."""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import AppNotificationType


class NotificationOut(BaseModel):
    """Notification lisible par son destinataire."""

    id: UUID
    employee_id: str | None
    type: AppNotificationType
    title: str
    message: str
    link: str | None
    audience: list[str] = Field(default_factory=list)
    read_at: datetime | None
    created_at: datetime


class NotificationSummary(BaseModel):
    """Compte des notifications non lues."""

    unread: int
    total: int


class AuditEntryOut(BaseModel):
    """Entrée du journal d'audit : nominative, réservée à l'administrateur."""

    id: UUID
    at: datetime
    actor: str
    action: str
    target: str
    detail: str
    employee_id: str | None
    ip: str | None


class KpiOut(BaseModel):
    """Un KPI calculé sur les données réelles."""

    code: str
    label: str
    definition: str
    target: float
    current: float
    unit: str
    direction: str


class TrainingNeedOut(BaseModel):
    """Besoin de formation agrégé : aucun collaborateur n'y figure."""

    id: str
    skill: str
    department: str
    employees_concerned: int = Field(alias="employeesConcerned")
    average_gap: float = Field(alias="averageGap")
    priority: str
    recommended_formats: list[str] = Field(alias="recommendedFormats")
    trend: float

    model_config = ConfigDict(populate_by_name=True)


class TrendPointOut(BaseModel):
    """Point d'une série de tendance, agrégée par compétence."""

    month: str
    level: float


class SkillTrendOut(BaseModel):
    """Série de niveaux moyens d'une compétence."""

    skill: str
    points: list[TrendPointOut]


class ExportOut(BaseModel):
    """Export RH proposé : toujours agrégé, jamais nominatif."""

    id: str
    type: str
    title: str
    format: str
    scope: str
    records: int
    anonymised: bool = True


class ExportContentOut(BaseModel):
    """Export RH généré : contenu agrégé, prêt à télécharger."""

    type: str
    title: str
    format: str
    scope: str
    records: int
    anonymised: bool = True
    generated_at: datetime
    content: str


class KpiCaptureOut(BaseModel):
    """Photo horodatée des 13 KPI."""

    id: UUID
    captured_at: datetime
    payload: list[Any] = Field(default_factory=list)
