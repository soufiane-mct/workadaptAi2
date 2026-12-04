"""Contrats des compétences et des écarts."""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field

from app.models.enums import GapBasis, GapPriority, SkillSource


class SkillOut(BaseModel):
    """Compétence suivie et niveau estimé du collaborateur.

    `level` vaut `None` quand la compétence n'est pas évaluée : l'interface
    affiche alors « Niveau non évalué », jamais le 0 technique et jamais un
    déficit présenté comme vérifié.
    """

    code: str
    label: str
    category: str
    level: int | None
    target: int
    confidence: float
    trend: int
    source: SkillSource
    evaluated: bool
    last_assessed_at: datetime | None


class GapOut(BaseModel):
    """Écart actionnable, avec son niveau calculé par PostgreSQL.

    `basis` distingue un écart vérifié d'une simple exposition observée : une
    exposition porte un déficit nul et n'est jamais présentée comme un
    déficit vérifié.
    """

    id: UUID
    skill_code: str
    skill_label: str
    current_level: int
    target_level: int
    gap: int
    basis: GapBasis
    priority: GapPriority
    confidence: float
    inference: str
    sources: list[Any] = Field(default_factory=list)
    recommended_formats: list[Any] = Field(default_factory=list)
    status: str
    detected_at: datetime


class SkillsOverview(BaseModel):
    """Vue d'ensemble des compétences du collaborateur connecté."""

    employee_id: str
    skills: list[SkillOut] = Field(default_factory=list)
    gaps: list[GapOut] = Field(default_factory=list)
