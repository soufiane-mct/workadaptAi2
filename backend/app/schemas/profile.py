"""Contrats du profil collaborateur et des consentements."""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import Domain


class ProfileOut(BaseModel):
    """Profil d'un collaborateur, strictement le sien."""

    employee_id: str
    first_name: str
    last_name: str
    email: str
    department: str | None
    job_title: str | None
    domain: Domain | None
    tools: list[Any] = Field(default_factory=list)
    goals: str | None
    cv: dict[str, Any] | None
    past_trainings: list[Any] = Field(default_factory=list)
    preferences: dict[str, Any] = Field(default_factory=dict)
    onboarding_completed_at: datetime | None


class ProfileUpdate(BaseModel):
    """Mise à jour des informations que le collaborateur peut gérer lui-même."""

    model_config = ConfigDict(str_strip_whitespace=True)

    first_name: str | None = Field(default=None, min_length=1, max_length=80)
    last_name: str | None = Field(default=None, min_length=1, max_length=80)
    department: str | None = Field(default=None, max_length=120)
    job_title: str | None = Field(default=None, max_length=160)
    domain: Domain | None = None
    tools: list[Any] | None = None
    goals: str | None = Field(default=None, max_length=2000)
    preferences: dict[str, Any] | None = None


class ConsentOut(BaseModel):
    """État des deux consentements distincts."""

    employee_id: str
    collect: bool
    share_with_supervisor: bool


class InterviewIn(BaseModel):
    """Réponses d'un entretien de diagnostic, transmises au serveur.

    Le navigateur n'est pas une autorité : le serveur ne conserve que les
    réponses portant sur un thème du questionnaire, et **recalcule** le
    diagnostic à partir de ces réponses.
    """

    model_config = ConfigDict(str_strip_whitespace=True)

    answers: dict[str, str] = Field(default_factory=dict)
    statuses: dict[str, str] = Field(default_factory=dict)


class InterviewOut(BaseModel):
    """Entretien servi par le serveur et diagnostic qu'il en tire."""

    script: list[dict[str, Any]] = Field(default_factory=list)
    session: dict[str, Any] | None = None
    diagnostic: dict[str, Any] | None = None
    event_id: UUID | None = None
    declared_skills: list[str] = Field(default_factory=list)


class SkillHistoryOut(BaseModel):
    """Trace d'une évolution de niveau, telle que l'interface la restitue."""

    id: UUID
    at: datetime
    skill_code: str
    skill_label: str
    previous_level: int
    new_level: int
    cause: str
    confidence: float


class ConsentUpdate(BaseModel):
    """Modification d'un consentement, toujours tracée."""

    model_config = ConfigDict(str_strip_whitespace=True)

    collect: bool | None = None
    share_with_supervisor: bool | None = None
    reason: str | None = Field(default=None, max_length=255)


class PurgeReportOut(BaseModel):
    """Compte rendu d'une purge volontaire des données de collecte."""

    employee_id: str
    total_supprime: int
    evenements_supprimes: int
    executions_supprimees: int
    preuves_supprimees: int
    ecarts_supprimes: int
    estimations_supprimees: int
    historique_supprime: int
    notifications_supprimees: int
    jetons_revoques: int
    conservees: dict[str, int] = Field(default_factory=dict)
