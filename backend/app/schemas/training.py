"""Contrats du domaine Formation."""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import Domain, ProgramOrigin, TrainingFormat, TrainingRequestStatus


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
    # Origine du parcours : les règles du serveur, ou une composition
    # proposée par un agent puis validée par le serveur. Cette valeur est
    # décidée par le serveur.
    origin: ProgramOrigin = ProgramOrigin.DETERMINISTE
    generator_run_id: UUID | None = None


class ProgramOriginOut(BaseModel):
    """Origine d'un parcours, et traçabilité de sa production.

    Le collaborateur et l'encadrant doivent pouvoir savoir, **par la
    donnée**, si le parcours qu'ils lisent a été écrit par les règles du
    serveur ou composé par un agent — et, dans ce cas, par quel modèle.
    """

    #: Origine du parcours, décidée par le serveur.
    origin: ProgramOrigin
    #: Version du parcours : elle est incrémentée à chaque modification.
    version: int
    #: Exécution d'agent à l'origine du parcours, si elle existe.
    generator_run_id: UUID | None = None
    #: Modèle **réellement** utilisé par l'agent, si le parcours est composé.
    model: str | None = None
    #: Libellé lisible, destiné à l'interface.
    libelle: str


class CurriculumAgentOut(BaseModel):
    """État de l'agent formateur pour une demande de formation.

    Un travail en attente est dit « en attente » : il n'est jamais présenté
    comme un curriculum. Un curriculum indisponible laisse le parcours
    déterministe en place, et le collaborateur voit pourquoi.
    """

    #: État de l'agent (`NON_DEMANDE`, `EN_ATTENTE`, `EN_COURS`, `PRET`, …).
    statut: str
    #: Message lisible, en français.
    message: str
    #: Code d'erreur, sans contenu ni donnée personnelle.
    code_erreur: str | None = None
    #: Identifiant du travail, pour la traçabilité.
    job_id: str | None = None
    #: Date de fin du travail, si le travail est terminé.
    termine_le: str | None = None
    #: Plan produit par l'agent, s'il a été validé par le serveur.
    plan: dict[str, Any] | None = None


class TutorMessageIn(BaseModel):
    """Message du collaborateur au tuteur.

    Le message est **conservé** avant d'être traité : la conversation ne
    perd jamais un tour, même si la réponse du tuteur échoue.
    """

    model_config = ConfigDict(str_strip_whitespace=True)

    #: Ce que le collaborateur écrit. La longueur minimale évite les
    #: messages vides, qui ne pourraient rien apprendre au tuteur.
    message: str = Field(min_length=3, max_length=4000)


class TutorExerciseOut(BaseModel):
    """Exercice supplémentaire proposé par le tuteur."""

    prompt: str
    attendus: list[str] = Field(default_factory=list)
    indices: list[str] = Field(default_factory=list)


class TutorTurnOut(BaseModel):
    """Tour de conversation, tel qu'il est affiché."""

    id: str
    unit_id: str
    role: str
    contenu: str
    indices: list[str] = Field(default_factory=list)
    exercice_supplementaire: dict[str, Any] | None = None
    #: Signal de compréhension : ce n'est **pas** un niveau.
    comprehension: str | None = None
    agent_run_id: str | None = None
    at: datetime | None = None


class TutorConversationOut(BaseModel):
    """Conversation du tuteur sur une unité, et état de l'agent.

    L'état de l'agent est renvoyé avec la conversation : l'interface sait
    ainsi qu'une réponse est en préparation, sans avoir à le deviner.
    """

    request_id: UUID
    unit_id: str
    #: Tours de la conversation, du plus ancien au plus récent.
    tours: list[TutorTurnOut] = Field(default_factory=list)
    #: Contexte de l'unité : objectif et notions.
    unite: dict[str, Any] = Field(default_factory=dict)
    #: État de l'agent tuteur.
    agent: dict[str, Any] = Field(default_factory=dict)
    #: Message lisible, destiné à l'interface.
    message: str = ""


class ContentAgentOut(BaseModel):
    """État de l'agent « formateur » (contenu) pour une demande.

    Un travail en attente est dit « en attente » : il n'est jamais présenté
    comme un contenu. Un contenu indisponible laisse le parcours
    déterministe en place, et le collaborateur voit pourquoi.
    """

    #: État de l'agent (`NON_DEMANDE`, `EN_ATTENTE`, `EN_COURS`, `PRET`, …).
    statut: str
    #: Message lisible, en français.
    message: str
    #: Code d'erreur, sans contenu ni donnée personnelle.
    code_erreur: str | None = None
    #: Identifiant du travail, pour la traçabilité.
    job_id: str | None = None
    #: Date de fin du travail, si le travail est terminé.
    termine_le: str | None = None
    #: Contenu produit, s'il a été validé par le serveur.
    contenu: dict[str, Any] | None = None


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
