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
    """État des trois consentements distincts.

    `ai_transfer` porte le consentement au transfert vers le fournisseur
    IA (Groq, hors Union européenne). Il est **distinct** des deux autres :
    les confondre ferait dépendre un transfert vers un tiers d'un clic
    destiné à autre chose.
    """

    employee_id: str
    collect: bool
    share_with_supervisor: bool
    ai_transfer: bool


class OrigineContenuOut(BaseModel):
    """Provenance d'un contenu présenté au collaborateur.

    `origin` vaut `DETERMINISTE` pour un contenu écrit par les règles du
    serveur, et `AGENT` pour un contenu réellement composé par un modèle.
    Le modèle n'est nommé que dans ce second cas : un contenu statique
    n'est jamais présenté comme une production de modèle.
    """

    #: Nature du contenu : `PARCOURS`, `EPREUVE` ou `ECART`.
    type: str
    #: Identifiant du contenu.
    reference: UUID
    #: Titre affiché.
    titre: str
    #: Origine décidée par le serveur.
    origin: str
    #: Modèle réellement utilisé, quand le contenu vient d'un agent.
    model: str | None = None
    #: Version du contenu, quand elle existe.
    version: int | None = None
    #: Date de production du contenu.
    generated_at: datetime | None = None
    #: Libellé lisible, destiné à l'interface.
    libelle: str


class OrigineResumeOut(BaseModel):
    """Répartition exacte des contenus par origine.

    Elle est calculée sur les données, jamais conjecturée : c'est le
    décompte de ce que la personne a réellement sous les yeux.
    """

    total: int
    par_origine: dict[str, int] = Field(default_factory=dict)
    produits_par_un_modele: int


class OriginsOut(BaseModel):
    """Provenance de tout le parcours du collaborateur connecté."""

    employee_id: str
    contenus: list[OrigineContenuOut] = Field(default_factory=list)
    resume: OrigineResumeOut


class InterviewIn(BaseModel):
    """Réponses d'un entretien de diagnostic, transmises au serveur.

    Le navigateur n'est pas une autorité : le serveur ne conserve que les
    réponses portant sur un thème du questionnaire, et **recalcule** le
    diagnostic à partir de ces réponses.

    `relances` trace le nombre de relances demandées, par thème. Ce n'est
    qu'une **trace** : le décompte qui fait foi reste celui du serveur.
    """

    model_config = ConfigDict(str_strip_whitespace=True)

    answers: dict[str, str] = Field(default_factory=dict)
    statuses: dict[str, str] = Field(default_factory=dict)
    relances: dict[str, int] = Field(default_factory=dict)


class InterviewOut(BaseModel):
    """Entretien servi par le serveur et diagnostic qu'il en tire."""

    script: list[dict[str, Any]] = Field(default_factory=list)
    session: dict[str, Any] | None = None
    diagnostic: dict[str, Any] | None = None
    event_id: UUID | None = None
    declared_skills: list[str] = Field(default_factory=list)


class AgentElementOut(BaseModel):
    """Un élément extrait d'un document par l'agent.

    La citation est **restituée** dans le texte réel du collaborateur :
    c'est le serveur qui l'a vérifiée dans le document source avant de la
    rendre. Le numéro de ligne est celui du document d'origine.
    """

    intitule: str
    organisation: str | None = None
    debut: str | None = None
    fin: str | None = None
    competence_code: str | None = None
    citation: str
    ligne: int
    statut_catalogue: str | None = None
    famille: str | None = None


class AgentExtractionOut(BaseModel):
    """Extraction produite par l'agent « lecture de document »."""

    experiences: list[AgentElementOut] = Field(default_factory=list)
    certifications: list[AgentElementOut] = Field(default_factory=list)
    projects: list[AgentElementOut] = Field(default_factory=list)
    tools: list[AgentElementOut] = Field(default_factory=list)


class AgentCvStatusOut(BaseModel):
    """État de l'agent « lecture de document », pour un collaborateur.

    `extraction` est renseigné **seulement** quand l'agent a produit un
    contenu validé. Tant que le travail est en attente, l'interface le
    dit : elle ne comble pas le vide.
    """

    statut: str
    message: str
    code_erreur: str | None = None
    job_id: str | None = None
    termine_le: str | None = None
    extraction: AgentExtractionOut | None = None


class RelanceIn(BaseModel):
    """Demande de relance sur un thème de l'entretien."""

    model_config = ConfigDict(str_strip_whitespace=True)

    theme: str = Field(min_length=1, max_length=120)
    reponse: str = Field(default="", max_length=8000)


class RelanceOut(BaseModel):
    """État d'une relance d'entretien.

    `source` dit **d'où vient** la question : `agent` quand elle a été
    formulée par le modèle, `deterministe` quand elle vient des règles du
    serveur. `libelle` porte la même information, en clair, pour
    l'interface : une question déterministe n'est jamais présentée comme
    une analyse.
    """

    theme: str
    question: str | None = None
    source: str
    libelle: str
    statut: str
    relance: int
    max_relances: int
    code_erreur: str | None = None
    message: str | None = None


class AncrageQuestionOut(BaseModel):
    """Source utilisée par l'agent pour formuler sa question.

    `extrait` est le fragment **verbatim** que le serveur a retrouvé dans la
    source : c'est ce contrôle qui garantit qu'aucune expérience n'est
    inventée.
    """

    source: str
    extrait: str


class QuestionEntretienOut(BaseModel):
    """État de la question contextuelle d'un thème d'entretien.

    Même contrat que la relance : `source` dit **d'où vient** la question,
    `libelle` le dit en clair, et le repli déterministe du serveur est
    toujours servi, jamais un silence.
    """

    theme: str
    question: str
    source: str
    libelle: str
    statut: str
    code_erreur: str | None = None
    message: str | None = None
    elements_attendus: list[str] = Field(default_factory=list)
    ancrages: list[AncrageQuestionOut] = Field(default_factory=list)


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
    ai_transfer: bool | None = None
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
