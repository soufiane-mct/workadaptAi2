"""Catalogue versionné, propositions de catalogue et recherches web.

Trois tables servent la veille technologique :

- `catalogue_versions` — l'**historique** du catalogue des outils. Chaque
  version porte son contenu, son empreinte SHA-256, son origine et sa date.
  Elle est **globale**, comme la table `skills` : le catalogue est une
  référence du produit, pas une donnée d'entreprise. Une entreprise ne
  possède donc pas sa propre copie du catalogue, et une décision
  d'approbation n'est pas un fait cloisonné.
- `catalogue_proposals` — les propositions d'outils à revoir. Elles sont
  **cloisonnées** : une entreprise voit ses propositions, pas celles des
  autres. Une proposition n'est jamais publiée par l'agent : elle attend
  une décision humaine.
- `web_search_runs` — le **journal** des recherches web. Il est
  cloisonné, et c'est lui qui porte le décompte du budget de requêtes.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, Index, Integer, String, Text, Uuid, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import (
    Base,
    JSONType,
    TenantMixin,
    TimestampMixin,
    UUIDPrimaryKeyMixin,
    enum_type,
)
from app.models.enums import ProposalOrigin, ProposalStatus, WebProvider, WebSearchStatus


class CatalogueVersion(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Une version du catalogue des outils.

    Le contenu est conservé **entier** : une version n'est pas un diff,
    c'est un état. C'est ce qui permet de relire ce que le catalogue
    contenait au moment où une analyse a été produite, et de vérifier
    qu'une version donnée a bien l'empreinte annoncée.
    """

    __tablename__ = "catalogue_versions"

    #: Version du catalogue, telle qu'elle est citée par les analyses.
    version: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        unique=True,
        index=True,
        comment="Version du catalogue, citée par les analyses",
    )

    #: Empreinte SHA-256 du contenu canonique.
    sha256: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        index=True,
        comment="Empreinte SHA-256 du contenu canonique",
    )

    #: Contenu canonique : `version`, `updatedAt`, `suivies`, `catalogue`.
    contenu: Mapped[dict[str, Any]] = mapped_column(
        JSONType,
        nullable=False,
        comment="Contenu canonique du catalogue à cette version",
    )

    #: Origine de la version : `INITIAL` ou `PROPOSITION_APPROUVEE`.
    origine: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="INITIAL",
        comment="Origine de la version",
    )

    #: Proposition à l'origine de la version, quand elle vient d'une
    #: approbation. Aucune clé étrangère : la proposition et la version
    #: se font référence, et une clé étrangère créerait un cycle.
    proposal_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        nullable=True,
        index=True,
        comment="Proposition à l'origine de la version, si elle vient d'une approbation",
    )

    #: Note lisible : ce que cette version change.
    note: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        comment="Ce que cette version change",
    )


class CatalogueProposal(Base, UUIDPrimaryKeyMixin, TimestampMixin, TenantMixin):
    """Proposition d'ajout au catalogue des outils, en attente de décision.

    Une proposition porte **toujours** au moins une source datée. Une
    proposition issue du web porte une URL ; une proposition issue du
    signal local porte l'observation du collecteur qui l'a motivée.
    """

    __tablename__ = "catalogue_proposals"
    __table_args__ = (
        # Une seule proposition **en attente** par outil et par entreprise :
        # le catalogue ne se remplit pas de doublons.
        Index(
            "uq_catalogue_proposals_pending",
            "organization_id",
            "outil",
            unique=True,
            postgresql_where=text("statut = 'PENDING'"),
        ),
    )

    #: Outil proposé, **normalisé** (minuscules, espaces compactés).
    outil: Mapped[str] = mapped_column(
        String(160), nullable=False, index=True, comment="Outil proposé, normalisé"
    )

    #: Libellé lisible proposé pour l'outil.
    libelle: Mapped[str] = mapped_column(
        String(160), nullable=False, comment="Libellé lisible proposé"
    )

    #: Famille de l'outil, telle que le catalogue les connaît.
    famille: Mapped[str] = mapped_column(
        String(160), nullable=False, default="Autre", comment="Famille de l'outil"
    )

    #: Justification rédigée par l'agent : ce que l'observation ou la
    #: recherche établit, et pourquoi l'outil mérite d'entrer au catalogue.
    justification: Mapped[str] = mapped_column(
        Text, nullable=False, comment="Justification rédigée par l'agent"
    )

    #: Sources citées : `[{url, date, titre, type}]`. La date est
    #: obligatoire ; l'URL l'est pour une proposition issue du web.
    sources: Mapped[list[Any]] = mapped_column(
        JSONType,
        nullable=False,
        default=list,
        comment="Sources citées, avec leur date",
    )

    #: Compétence suivie visée, **si** l'administrateur en choisit une à
    #: l'approbation. Vide tant que la décision n'est pas prise.
    competence_code: Mapped[str | None] = mapped_column(
        String(64),
        nullable=True,
        comment="Compétence suivie visée, si l'administrateur en choisit une",
    )

    #: État de la proposition.
    statut: Mapped[ProposalStatus] = mapped_column(
        enum_type(ProposalStatus, "catalogue_proposal_status"),
        nullable=False,
        default=ProposalStatus.PENDING,
        index=True,
    )

    #: Origine de la proposition.
    origine: Mapped[ProposalOrigin] = mapped_column(
        enum_type(ProposalOrigin, "catalogue_proposal_origin"),
        nullable=False,
        default=ProposalOrigin.SIGNAL_LOCAL,
    )

    #: Version du catalogue **en vigueur** quand la proposition a été faite.
    catalogue_version: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        comment="Version du catalogue en vigueur au moment de la proposition",
    )

    #: Version du catalogue **produite** par l'approbation, si elle a été
    #: approuvée.
    version_appliquee: Mapped[str | None] = mapped_column(
        String(32),
        nullable=True,
        comment="Version du catalogue produite par l'approbation",
    )

    #: Identifiant du compte qui a décidé.
    decide_par: Mapped[str | None] = mapped_column(
        String(64), nullable=True, comment="Compte ayant décidé"
    )

    #: Date de la décision.
    decide_le: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, comment="Date de la décision"
    )

    #: Motif de la décision : obligatoire pour un refus.
    motif: Mapped[str | None] = mapped_column(Text, nullable=True, comment="Motif de la décision")


class WebSearchRun(Base, UUIDPrimaryKeyMixin, TenantMixin):
    """Une recherche web réellement émise.

    C'est la **trace** du budget : le compteur mensuel et quotidien se lit
    ici. Une recherche bloquée est enregistrée aussi : une absence de clé
    doit se voir, pas se perdre dans un silence.
    """

    __tablename__ = "web_search_runs"

    #: Fournisseur qui a été sollicité.
    provider: Mapped[WebProvider] = mapped_column(
        enum_type(WebProvider, "web_search_provider"), nullable=False
    )

    #: Requête émise.
    requete: Mapped[str] = mapped_column(String(512), nullable=False, comment="Requête émise")

    #: État de la recherche.
    statut: Mapped[WebSearchStatus] = mapped_column(
        enum_type(WebSearchStatus, "web_search_status"),
        nullable=False,
        default=WebSearchStatus.SUCCESS,
        index=True,
    )

    #: Nombre de résultats retenus.
    resultats: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    #: Code stable de l'échec, quand il y en a un.
    code_erreur: Mapped[str | None] = mapped_column(String(64), nullable=True)

    #: Date de la recherche.
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
