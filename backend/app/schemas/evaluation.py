"""Contrats du domaine Évaluation et Certification."""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import EvaluationMethod, EvaluationOrigin, EvaluationStatus, RemediationStatus


class EvaluationOpenIn(BaseModel):
    """Choix de la méthode d'évaluation, après la fin de la formation."""

    model_config = ConfigDict(str_strip_whitespace=True)

    method: EvaluationMethod


class EvaluationAnswersIn(BaseModel):
    """Réponses transmises à l'épreuve.

    Les réponses libres sont des chaînes, les réponses à choix sont des listes
    d'index : la forme est celle du contrat frontend.
    """

    model_config = ConfigDict(extra="allow")

    answers: dict[str, Any] = Field(default_factory=dict)


class EvaluationOut(BaseModel):
    """Épreuve d'évaluation, telle que le frontend la consomme."""

    id: UUID
    request_id: UUID
    employee_id: str
    method: EvaluationMethod
    status: EvaluationStatus
    document: dict[str, Any]
    answers: dict[str, Any]
    duration_minutes: int
    attempt: int
    draft_saved_at: datetime | None
    opened_at: datetime | None
    submitted_at: datetime | None
    #: Origine de l'épreuve : règles du serveur, ou composition par un agent.
    origin: EvaluationOrigin = EvaluationOrigin.DETERMINISTE


class EvaluationOriginOut(BaseModel):
    """Origine d'une épreuve, et modèle qui l'a composée.

    L'origine est une donnée du serveur : elle n'est jamais recomposée par
    l'interface, et le modèle nommé est celui que la base a réellement
    enregistré.
    """

    origin: EvaluationOrigin
    version: int = 1
    model: str | None = None
    label: str
    generated_at: str | None = None
    agent_status: str = "NON_DEMANDE"
    agent_message: str = ""


class EvaluationRecordOut(BaseModel):
    """Correction : score pondéré, seuil et exigences éliminatoires."""

    id: UUID
    evaluation_id: UUID
    request_id: UUID
    score: float
    passed: bool
    pass_score: int
    decision: str
    blocking_failures: list[str] = Field(default_factory=list)
    criterion_results: list[Any] = Field(default_factory=list)
    report: dict[str, Any]
    corrected_at: datetime


class TeamEvaluationOut(BaseModel):
    """Résultat d'évaluation d'un membre de l'équipe, pour l'encadrant.

    L'épreuve et sa correction sont livrées ensemble : l'encadrant n'a pas
    à appeler un endpoint collaborateur pour lire le résultat de son équipe,
    et le serveur reste seul juge du périmètre affiché.
    """

    id: UUID
    request_id: UUID
    employee_id: str
    employee_name: str
    method: EvaluationMethod
    status: EvaluationStatus
    score: float | None = None
    passed: bool | None = None
    pass_score: int = 75
    decision: str | None = None
    report: dict[str, Any] = Field(default_factory=dict)
    corrected_at: datetime | None = None


class CertificateOut(BaseModel):
    """Certificat interne, sans valeur réglementaire."""

    id: UUID
    serial: str
    request_id: UUID
    evaluation_id: UUID
    employee_id: str
    employee_name: str = ""
    formation_title: str
    skill_label: str
    method: EvaluationMethod
    format: str
    score: float
    level_before: int
    level_after: int
    criteria: list[Any] = Field(default_factory=list)
    #: Dossier de certification rédigé après la délivrance. Vide tant que
    #: l'agent ne l'a pas produit : le certificat reste valable.
    dossier: dict[str, Any] = Field(default_factory=dict)
    issued_at: datetime
    #: Date de révocation. `None` signifie « valide ». Un certificat révoqué
    #: reste consultable : il n'est jamais supprimé.
    revoked_at: datetime | None = None
    #: Motif de révocation, sans donnée personnelle.
    revoked_reason: str | None = None


class CertificateRevokeIn(BaseModel):
    """Motif de révocation d'un certificat, saisi par l'administrateur.

    Le motif est **obligatoire** et borné : il est journalisé et affiché
    dans le PDF, sans jamais contenir de donnée personnelle superflue.
    """

    reason: str = Field(min_length=5, max_length=255)


class CertificateVerifyIn(BaseModel):
    """Numéro de série présenté pour vérification."""

    model_config = ConfigDict(str_strip_whitespace=True)

    serial: str = Field(min_length=3, max_length=64)


class RemediationOut(BaseModel):
    """Remédiation non bloquante ouverte après un échec."""

    id: UUID
    request_id: UUID
    evaluation_id: UUID | None
    employee_id: str
    status: RemediationStatus
    reason: str
    created_at: datetime
    closed_at: datetime | None


class FinalizationOut(BaseModel):
    """Issue de la clôture d'une épreuve."""

    outcome: str
    certificate_id: UUID | None = None
    serial: str | None = None
    remediation_id: UUID | None = None
    report: dict[str, Any] = Field(default_factory=dict)


class RelectureItemOut(BaseModel):
    """Appréciation qualitative d'une réponse libre.

    Le verdict est une **lecture** : il ne modifie ni la note, ni le seuil,
    ni la décision, qui restent ceux du serveur.
    """

    item: str
    verdict: str
    resume: str
    points_forts: list[str] = Field(default_factory=list)
    points_a_ameliorer: list[str] = Field(default_factory=list)
    citations: list[dict[str, Any]] = Field(default_factory=list)


class RelectureOut(BaseModel):
    """Relecture qualitative des réponses libres, et son état.

    L'interface sait **ce qu'elle affiche** : une relecture produite par un
    agent, ou un repli explicite. Elle ne recompose jamais l appreciation,
    et ne la présente jamais comme une note.
    """

    status: str = "NON_DEMANDE"
    message: str = ""
    code_erreur: str | None = None
    job_id: UUID | None = None
    termine_le: str | None = None
    #: Relecture portée par le rapport, si elle existe.
    items: list[RelectureItemOut] = Field(default_factory=list)
    #: Origine de la relecture : règles du serveur, ou lecture par un agent.
    origin: str | None = None
    #: Modèle qui a produit la relecture, tel que la base l'a enregistré.
    model: str | None = None
    generated_at: str | None = None
