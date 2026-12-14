"""Contrats de la veille technologique et de la revue du catalogue."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import ProposalOrigin, ProposalStatus


class SourcePropositionOut(BaseModel):
    """Source citée par une proposition.

    `url` est vide pour une source d'observation : elle porte alors une
    **référence pseudonyme**, et l'interface le dit.
    """

    #: URL de la source, ou `None` pour une observation locale.
    url: str | None = None
    #: Référence pseudonyme de la source, quand elle n'a pas d'URL.
    reference: str | None = None
    #: Date de la source : publication si elle est connue, consultation sinon.
    date: str
    #: Date de publication, quand elle est connue.
    date_publication: str | None = None
    #: Titre de la source.
    titre: str
    #: Nature de la source : `WEB` ou `OBSERVATION`.
    type: str


class PropositionCatalogueOut(BaseModel):
    """Proposition d'outil, telle que l'administrateur la décide."""

    id: UUID
    outil: str
    libelle: str
    famille: str
    justification: str
    sources: list[SourcePropositionOut] = Field(default_factory=list)
    competence_code: str | None = None
    statut: ProposalStatus
    origine: ProposalOrigin
    catalogue_version: str
    version_appliquee: str | None = None
    motif: str | None = None
    created_at: datetime
    decide_le: datetime | None = None


class CatalogueEtatOut(BaseModel):
    """État du catalogue des outils."""

    version: str
    empreinte: str
    mis_a_jour_le: str
    suivies: int
    catalogue: int
    erreur: str | None = None


class RechercheWebEtatOut(BaseModel):
    """État de la recherche web et de son budget.

    `fournisseur` vaut `REGISTRES` quand aucune clé n'est configurée : les
    registres publics sont interrogeables sans compte ni secret. Ce n'est
    pas pour autant une recherche **par mot-clé** : `mot_cle_disponible`
    dit la vérité sur ce qui est possible.
    """

    fournisseur: str | None = None
    disponible: bool
    #: Vrai si une recherche par mot-clé est possible (Brave ou Tavily).
    mot_cle_disponible: bool = False
    #: Vrai si les registres publics sont interrogeables.
    registres_disponibles: bool = True
    requetes_jour: int
    requetes_mois: int
    plafond_jour: int
    plafond_mois: int


class CompetenceSuivieOut(BaseModel):
    """Compétence suivie, que l'administrateur peut viser à l'approbation.

    Le référentiel des compétences est **global** : c'est une référence
    du produit, comme le catalogue des outils. Le serveur refuse de toute
    façon une compétence qui n'existe pas.
    """

    code: str
    label: str
    category: str


class VeilleEtatOut(BaseModel):
    """État complet de la veille, pour l'espace d'administration."""

    catalogue: CatalogueEtatOut
    propositions: dict[str, int] = Field(default_factory=dict)
    recherche_web: RechercheWebEtatOut
    agent: dict[str, Any] = Field(default_factory=dict)
    propositions_liste: list[PropositionCatalogueOut] = Field(default_factory=list)
    #: Compétences suivies réellement présentes au référentiel.
    competences: list[CompetenceSuivieOut] = Field(default_factory=list)


class VeilleDepotOut(BaseModel):
    """Compte rendu du dépôt d'une veille."""

    candidats: int = 0
    sources: int = 0
    requetes_web: int = 0
    lots: int = 0
    jobs: list[str] = Field(default_factory=list)
    bloque: str | None = None
    message: str | None = None


class VeilleMetierEtatOut(BaseModel):
    """État de la veille métier : exigences établies, sources, agent.

    L'administrateur voit **ce qui a été établi** et **d'où** : chaque
    exigence porte sa source, sa date de publication, sa date de
    consultation et le modèle qui l'a formulée.

    La veille métier ne modifie **rien** d'autre : elle ne touche ni aux
    niveaux, ni aux cibles, ni aux parcours. Elle alimente l'analyse
    d'écart, qui reste la seule à comparer le collaborateur au marché.
    """

    #: État de l'agent de veille métier.
    agent: dict[str, Any] = Field(default_factory=dict)
    #: Compteurs du référentiel des exigences.
    marche: dict[str, Any] = Field(default_factory=dict)
    #: Exigences établies, les plus importantes d'abord.
    exigences: list[Any] = Field(default_factory=list)
    #: État de la recherche web et de son budget.
    recherche_web: RechercheWebEtatOut


class PropositionDecisionIn(BaseModel):
    """Décision humaine sur une proposition."""

    model_config = ConfigDict(extra="forbid")

    #: Motif de la décision : obligatoire pour un refus ou une demande de
    #: modification.
    motif: str = Field(min_length=3, max_length=500)

    #: Compétence suivie visée, pour une approbation. Elle doit exister :
    #: le serveur refuse une compétence inventée.
    competence_code: str | None = Field(default=None, max_length=64)


class VeilleLancementIn(BaseModel):
    """Demande de veille : le signal local, et des requêtes web optionnelles."""

    model_config = ConfigDict(extra="forbid")

    #: Requêtes web à exécuter, en plus du signal local observé.
    requetes_web: list[str] = Field(default_factory=list, max_length=5)
