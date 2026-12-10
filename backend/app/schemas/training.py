"""Contrats du domaine Formation."""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import Domain, TrainingFormat, TrainingRequestStatus


class TrainingRequestIn(BaseModel):
    """Demande de formation adossée à un écart."""

    model_config = ConfigDict(str_strip_whitespace=True)

    gap_id: UUID
    format: TrainingFormat
    justification: str | None = Field(default=None, max_length=2000)


class TrainingDecisionIn(BaseModel):
    """Décision du superviseur sur un parcours."""

    model_config = ConfigDict(str_strip_whitespace=True)

    decision: str = Field(pattern="^(APPROVE|REJECT|CHANGES)$")
    note: str = Field(default="", max_length=2000)
    removed_unit_ids: list[str] = Field(default_factory=list)
    adjusted_hours: float | None = Field(default=None, gt=0, le=400)


class EvidenceItemIn(BaseModel):
    """Élément d'une preuve : action, critère ou décision."""

    model_config = ConfigDict(str_strip_whitespace=True)

    label: str = Field(max_length=255)
    done: bool = False
    detail: str | None = Field(default=None, max_length=2000)


class StepEvidenceIn(BaseModel):
    """Preuve transmise par le collaborateur pour une unité."""

    model_config = ConfigDict(str_strip_whitespace=True)

    unit_id: str = Field(max_length=128)
    narrative: str = Field(default="", max_length=4000)
    duration_minutes: float = Field(default=0, ge=0, le=2000)
    kind: str = Field(default="CRITERIA", max_length=32)
    steps: list[EvidenceItemIn] = Field(default_factory=list)
    criteria: list[EvidenceItemIn] = Field(default_factory=list)
    decisions: list[EvidenceItemIn] = Field(default_factory=list)
    commands: list[str] = Field(default_factory=list)
    outputs: list[str] = Field(default_factory=list)


class CapstoneIn(BaseModel):
    """Preuve de fin du parcours."""

    model_config = ConfigDict(str_strip_whitespace=True)

    proof: str = Field(min_length=20, max_length=4000)


class DrillAnswersIn(BaseModel):
    """Réponses du collaborateur à un deck de drills.

    Le barème n'est jamais transmis : le client ne renvoie que les index
    choisis, le serveur corrige.
    """

    model_config = ConfigDict(str_strip_whitespace=True)

    answers: dict[str, list[int]] = Field(default_factory=dict)


class DrillQuestionVerdictOut(BaseModel):
    """Verdict de correction d'une question de drill."""

    id: str
    correct: bool
    answered: bool
    gradable: bool
    picked: list[int] = Field(default_factory=list)
    correct_indexes: list[int] = Field(default_factory=list)
    explanation: str = ""


class DrillVerdictOut(BaseModel):
    """Verdict de correction d'un deck de drills, calculé par le serveur."""

    deck_id: str
    score: int
    threshold: int
    passed: bool
    answered: int
    total: int
    results: list[DrillQuestionVerdictOut] = Field(default_factory=list)


class TrainingRequestOut(BaseModel):
    """Demande de formation, telle que le frontend la consomme."""

    id: UUID
    employee_id: str
    employee_name: str
    gap_id: UUID
    skill_code: str
    skill_label: str
    subject: str
    objective: str
    domain: Domain
    format: TrainingFormat
    level_from: int
    level_to: int
    status: TrainingRequestStatus
    justification: str | None
    estimated_hours: float
    supervisor_note: str | None
    modifications: list[Any] = Field(default_factory=list)
    requested_at: datetime
    decided_at: datetime | None
    started_at: datetime | None
    completed_at: datetime | None
    program_id: UUID | None = None
    progress_percent: int = 0
    # Suivi opérationnel du parcours. Ces compteurs viennent de la progression
    # **réelle** : l'encadrant ne doit pas lire « 0 % » et « 0 h » pour un
    # parcours terminé.
    units_done: int = 0
    units_total: int = 0
    minutes_spent: int = 0
    # Score de la dernière épreuve **corrigée** de la demande, quand elle
    # existe : seule une correction fait foi comme résultat.
    evaluation_score: int | None = None
    evaluation_passed: bool | None = None


class ProgramOut(BaseModel):
    """Parcours généré : contenu complet du format, seuil et durée."""

    id: UUID
    request_id: UUID
    format: TrainingFormat
    title: str
    pass_score: int
    duration_minutes: int
    content: dict[str, Any]
    completion: dict[str, Any]
    version: int


class TrainingProgressOut(BaseModel):
    """Progression réelle du collaborateur sur un parcours."""

    request_id: UUID
    employee_id: str
    percent: int
    current_unit_id: str | None
    units: list[Any] = Field(default_factory=list)
    notes: dict[str, Any] = Field(default_factory=dict)
    completed_at: datetime | None


class StepEvidenceOut(BaseModel):
    """Preuve d'étape et verdict du contrôle."""

    id: UUID
    request_id: UUID
    unit_id: str
    verified: bool
    verdict: str
    score: int
    confidence: float
    checked: list[str] = Field(default_factory=list)
    gaps: list[str] = Field(default_factory=list)
    feedback: str
    created_at: datetime


class UnitNotesIn(BaseModel):
    """Notes libres du collaborateur sur une unité."""

    model_config = ConfigDict(str_strip_whitespace=True)

    notes: str = Field(default="", max_length=8000)
