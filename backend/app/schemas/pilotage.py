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


class AnalyseQuotidienneOut(BaseModel):
    """Compte rendu du dépôt de l'analyse quotidienne des écarts.

    Le compte rendu est **agrégé** : il ne contient ni matricule, ni nom, ni
    e-mail. Il dit ce qui a été examiné, ce qui était déjà à jour, ce qui a
    été déposé, et — le cas échéant — pourquoi l'analyse n'a pas pu être
    engagée.
    """

    #: Nombre d'écarts ouverts examinés par le serveur.
    ecarts_examines: int
    #: Nombre d'écarts dont l'inférence était déjà à jour.
    ecarts_en_cache: int
    #: Nombre d'écarts retenus pour un lot.
    ecarts_a_analyser: int
    #: Nombre de lots déposés dans la file.
    lots: int
    #: Nombre de collaborateurs écartés (consentement absent, ou fait absent).
    collaborateurs_ecartes: int
    #: Travaux déposés, par identifiant.
    jobs: list[str] = Field(default_factory=list)
    #: Motif du blocage, quand l'analyse n'a pas pu être engagée.
    bloque: str | None = None
    #: Message lisible, destiné aux ressources humaines.
    message: str | None = None


class KpiOut(BaseModel):
    """Un KPI calculé sur les données réelles."""

    code: str
    label: str
    definition: str
    target: float
    current: float
    unit: str
    direction: str


class BoucleOut(BaseModel):
    """Compteurs agrégés de la boucle de développement.

    Ils décrivent le **volume** de la boucle : combien d'écarts ont été
    détectés, combien de parcours produits, approuvés, terminés, combien
    d'épreuves corrigées et combien de certificats délivrés. Aucun nom, aucun
    identifiant : c'est une lecture de pilotage, pas un annuaire.
    """

    ecarts_detectes: int
    parcours_generes: int
    parcours_approuves: int
    formations_terminees: int
    evaluations_corrigees: int
    certificats_delivres: int


class CertificationSkillOut(BaseModel):
    """Certificats délivrés pour une compétence."""

    skill: str
    count: int
    average_score: float
    methods: list[str] = Field(default_factory=list)
    formats: list[str] = Field(default_factory=list)


class CertificationMethodOut(BaseModel):
    """Certificats délivrés pour une méthode d'évaluation."""

    method: str
    count: int
    average_score: float
    share: float


class CertificationFormatOut(BaseModel):
    """Certificats délivrés pour un format de formation."""

    format: str
    count: int
    share: float


class CertificationTimelineOut(BaseModel):
    """Certificats délivrés par mois."""

    month: str
    count: int
    average_score: float
    share: float


class CertificationsAgregatOut(BaseModel):
    """Vue agrégée des certificats, sans aucune donnée nominative.

    L'écran RH ne lit jamais l'espace personnel du compte connecté : les
    ressources humaines n'ont pas de certificats, et l'administrateur n'a
    pas de parcours. Ces volumes sont donc calculés par le serveur.
    """

    total: int
    average_score: float
    skills: list[CertificationSkillOut] = Field(default_factory=list)
    methods: list[CertificationMethodOut] = Field(default_factory=list)
    formats: list[CertificationFormatOut] = Field(default_factory=list)
    timeline: list[CertificationTimelineOut] = Field(default_factory=list)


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
