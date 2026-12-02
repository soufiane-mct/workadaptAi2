"""Contrats des compétences et des écarts."""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field

from app.models.enums import GapPriority, SkillSource


class SkillOut(BaseModel):
    """Compétence suivie et niveau estimé du collaborateur."""

    code: str
    label: str
    category: str
    level: int
    target: int
    confidence: float
    trend: int
    source: SkillSource
    last_assessed_at: datetime | None


class GapOut(BaseModel):
    """Écart actionnable, avec son niveau calculé par PostgreSQL."""

    id: UUID
    skill_code: str
    skill_label: str
    current_level: int
    target_level: int
    gap: int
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
