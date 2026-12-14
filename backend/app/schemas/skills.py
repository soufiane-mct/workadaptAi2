"""Contrats des compétences et des écarts."""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field

from app.models.enums import GapBasis, GapPriority, InferenceOrigin, SkillSource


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


class TeamSkillOut(BaseModel):
    """Compétence suivie d'un membre de l'équipe, pour l'encadrant.

    Le contrat est celui du collaborateur (`SkillOut`) : `level` vaut `None`
    quand la compétence n'est pas évaluée. Une déclaration reste une
    déclaration, même vue par l'encadrant : elle ne devient jamais une preuve
    parce qu'elle change de lecteur.
    """

    employee_id: str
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


class ObservedFactOut(BaseModel):
    """Fait observé, horodaté et sourcé, qui appuie un écart.

    L'interface affiche ces faits **à côté** de l'inférence : c'est ce qui
    permet de lire l'analyse sans prendre une déduction pour une preuve.
    """

    id: UUID
    at: datetime
    source: str
    label: str
    verified: bool
    confidence: float


class MarketRequirementOut(BaseModel):
    """Exigence professionnelle du marché, avec sa provenance complète.

    Une exigence sans source n'est pas affichée : le serveur ne l'écrit
    jamais. Les deux dates sont conservées — la date de **publication** de
    la source et la date de **consultation** — parce qu'elles ne disent pas
    la même chose.
    """

    #: Identifiant stable de l'exigence : c'est lui que l'analyse cite.
    id: str
    #: Code de la compétence concernée.
    skill_code: str
    #: Libellé de la compétence.
    competence_label: str
    #: L'exigence elle-même.
    exigence: str
    #: Nature de l'exigence : technologie, cadre, outil, pratique, exigence.
    nature: str
    #: Importance selon le marché : critique, importante, émergente.
    importance: str
    #: Pourquoi cette exigence compte.
    explicite: str
    #: URL de la source — elle est obligatoire.
    source_url: str
    #: Titre de la source.
    source_title: str
    #: Date de **publication** de la source, quand elle est connue.
    source_date: datetime | None = None
    #: Date de **consultation** de la source.
    retrieved_at: datetime | None = None
    #: Fournisseur ayant fourni la source.
    provider: str
    #: Modèle réellement utilisé pour formuler l'exigence.
    model: str | None = None


class GapOut(BaseModel):
    """Écart actionnable, avec son niveau calculé par PostgreSQL.

    `basis` distingue un écart vérifié d'une simple exposition observée : une
    exposition porte un déficit nul et n'est jamais présentée comme un
    déficit vérifié. `observed_facts` porte les faits datés qui fondent
    l'écart.

    `priority` est une valeur **dérivée** du déficit courant : elle est
    recalculée à chaque progression, et `priority_updated_at` dit quand elle
    a été revue.

    `evaluated` dit si le **niveau courant** de l'écart repose sur une
    épreuve (`ASSESSED` / `CERTIFIED`). Il ne se déduit pas de `basis` :
    une base `VERIFIED` signifie seulement que l'écart n'est pas une
    simple exposition, et un écart créé par une déclaration est donc
    `VERIFIED` sans être évalué. Le serveur tranche, l'interface affiche.
    """

    id: UUID
    skill_code: str
    skill_label: str
    current_level: int
    target_level: int
    gap: int
    basis: GapBasis
    evaluated: bool
    priority: GapPriority
    priority_updated_at: datetime
    confidence: float
    inference: str
    #: Origine de l'inférence : règle du serveur, ou rédaction par un agent.
    #:
    #: L'interface affiche un badge différent selon cette valeur : une
    #: inférence rédigée par un agent n'est jamais confondue avec une règle
    #: du serveur.
    inference_origin: InferenceOrigin
    #: Modèle **réellement** utilisé, quand l'inférence vient d'un agent.
    inference_model: str | None = None
    #: Date de production de l'inférence.
    inference_at: datetime | None = None
    #: Faits **cités** par l'inférence, avec leur portée.
    inference_sources: list[Any] = Field(default_factory=list)
    #: Exigences du **marché** citées par l'inférence, avec leur portée et
    #: leur source. Elles sont conservées à part des faits : un fait vient
    #: du poste du collaborateur, une exigence vient du marché.
    inference_market: list[Any] = Field(default_factory=list)
    #: Divergence détectée par le serveur entre déclaration et observation.
    inference_divergence: dict[str, Any] | None = None
    #: Version du catalogue des outils utilisée par l'analyse, quand elle a
    #: été produite. Elle permet de relire l'analyse dans le contexte de sa
    #: version du catalogue.
    catalogue_version: str | None = None
    sources: list[Any] = Field(default_factory=list)
    recommended_formats: list[Any] = Field(default_factory=list)
    observed_facts: list[ObservedFactOut] = Field(default_factory=list)
    status: str
    detected_at: datetime


class SkillsOverview(BaseModel):
    """Vue d'ensemble des compétences du collaborateur connecté."""

    employee_id: str
    skills: list[SkillOut] = Field(default_factory=list)
    gaps: list[GapOut] = Field(default_factory=list)
