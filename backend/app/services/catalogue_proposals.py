"""Propositions de catalogue : dépôt, revue humaine, publication tracée.

Une proposition n'est **jamais** publiée par l'agent qui l'a rédigée. Elle
est déposée en attente, et elle attend une décision humaine explicite.

Le cycle est court et strict :

1. l'agent **rédige** une proposition : un outil, une justification, des
   sources datées ;
2. le serveur **contrôle** la proposition : au moins une source datée, et
   une URL pour une proposition issue du web ;
3. l'administrateur **décide** : approuver, refuser, ou demander une
   modification — chaque décision est journalisée ;
4. l'approbation **publie** une nouvelle version du catalogue, avec son
   empreinte.

Le serveur reste l'autorité : il refuse une compétence visée qui n'existe
pas, et il refuse d'approuver un outil déjà connu.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import CatalogueProposal, Skill, User
from app.models.enums import ProposalOrigin, ProposalStatus
from app.services import audit, catalogue


class PropositionRefusee(Exception):
    """La proposition ne peut pas être acceptée en l'état.

    Le code est stable : il est journalisé et renvoyé à l'interface.
    """

    #: Code stable de la cause du refus.
    code: str = "PROPOSITION_REFUSEE"

    def __init__(self, message: str, *, code: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class ResultatDepot:
    """Ce que le dépôt de propositions a réellement produit."""

    #: Nombre de propositions créées.
    creees: int = 0
    #: Nombre de propositions écartées (déjà en attente, ou invalides).
    ecartees: int = 0
    #: Codes des écarts, pour le compte rendu.
    motifs: tuple[str, ...] = ()


def _normaliser(outil: str) -> str:
    """Forme normalisée d'un nom d'outil."""
    return " ".join((outil or "").strip().lower().split())


def _sources_valides(sources: list[Any], origine: ProposalOrigin) -> list[dict[str, Any]]:
    """Contrôle les sources d'une proposition.

    Une proposition porte **au moins une source datée**. Une proposition
    issue du web porte une **URL** : une affirmation sans adresse n'est
    pas vérifiable.
    """
    retenues: list[dict[str, Any]] = []
    for source in sources or []:
        if not isinstance(source, dict):
            continue
        date = str(source.get("date") or "").strip()
        if not date:
            continue
        url = str(source.get("url") or "").strip()
        type_source = str(
            source.get("type") or ("WEB" if origine == ProposalOrigin.WEB else "OBSERVATION")
        )
        retenues.append(
            {
                "url": url or None,
                "date": date,
                "date_publication": source.get("date_publication"),
                "titre": str(source.get("titre") or "")[:255],
                "type": type_source,
            }
        )
    if not retenues:
        raise PropositionRefusee(
            "Une proposition doit porter au moins une source datée.",
            code="SOURCE_ABSENTE",
        )
    if origine == ProposalOrigin.WEB and not any(source["url"] for source in retenues):
        raise PropositionRefusee(
            "Une proposition issue du web doit porter au moins une URL.",
            code="URL_ABSENTE",
        )
    return retenues


def deposer(
    session: Session,
    *,
    outil: str,
    libelle: str,
    famille: str,
    justification: str,
    sources: list[Any],
    origine: ProposalOrigin = ProposalOrigin.SIGNAL_LOCAL,
    catalogue_version: str | None = None,
) -> CatalogueProposal | None:
    """Dépose une proposition **en attente**.

    La dépose est idempotente : un outil qui a déjà une proposition en
    attente n'en reçoit pas une seconde. Elle ne publie rien.
    """
    cle = _normaliser(outil)
    if not cle:
        raise PropositionRefusee(
            "Une proposition doit nommer un outil.",
            code="OUTIL_ABSENT",
        )
    if not (justification or "").strip():
        raise PropositionRefusee(
            "Une proposition doit porter une justification.",
            code="JUSTIFICATION_ABSENTE",
        )

    retenues = _sources_valides(sources, origine)

    deja = session.scalar(
        select(CatalogueProposal).where(
            CatalogueProposal.outil == cle,
            CatalogueProposal.statut == ProposalStatus.PENDING,
        )
    )
    if deja is not None:
        return None

    proposition = CatalogueProposal(
        outil=cle,
        libelle=(libelle or outil).strip()[:160],
        famille=(famille or "Autre").strip()[:160],
        justification=justification.strip(),
        sources=retenues,
        origine=origine,
        catalogue_version=catalogue_version or catalogue.version(),
        statut=ProposalStatus.PENDING,
    )
    session.add(proposition)
    session.flush()
    return proposition


def lister(
    session: Session,
    *,
    statut: ProposalStatus | None = None,
    maximum: int = 100,
) -> list[CatalogueProposal]:
    """Liste les propositions, de la plus récente à la plus ancienne."""
    requete = select(CatalogueProposal).order_by(
        CatalogueProposal.created_at.desc(), CatalogueProposal.id
    )
    if statut is not None:
        requete = requete.where(CatalogueProposal.statut == statut)
    return list(session.scalars(requete.limit(max(1, int(maximum)))).all())


def obtenir(session: Session, identifiant: str | uuid.UUID) -> CatalogueProposal | None:
    """Proposition par identifiant, ou `None`."""
    try:
        clef = uuid.UUID(str(identifiant))
    except (TypeError, ValueError):
        return None
    return session.get(CatalogueProposal, clef)


def _competence_existe(session: Session, code: str | None) -> str | None:
    """Vérifie qu'une compétence visée existe réellement."""
    if not code:
        return None
    normalise = code.strip().lower()
    if not normalise:
        return None
    competence = session.scalar(select(Skill).where(Skill.code == normalise))
    if competence is None:
        raise PropositionRefusee(
            f"La compétence « {normalise} » n'existe pas : une proposition "
            "ne peut pas viser une compétence inventée.",
            code="COMPETENCE_INCONNUE",
        )
    return competence.code


def approuver(
    session: Session,
    proposition: CatalogueProposal,
    *,
    decide_par: User,
    code_competence: str | None = None,
    motif: str | None = None,
) -> CatalogueProposal:
    """Approuve une proposition et publie une nouvelle version du catalogue.

    C'est le **seul** chemin de publication. L'agent n'y a pas accès.
    """
    if proposition.statut != ProposalStatus.PENDING:
        raise PropositionRefusee(
            "Seule une proposition en attente peut être approuvée.",
            code="PROPOSITION_DEJA_DECIDEE",
        )

    code = _competence_existe(session, code_competence)
    if catalogue.code_pour(proposition.outil) or catalogue.proposition_pour(proposition.outil):
        raise PropositionRefusee(
            "Cet outil est déjà connu du catalogue : il n'y a rien à publier.",
            code="OUTIL_DEJA_CONNU",
        )

    version = catalogue.appliquer_proposition(
        session,
        outil=proposition.outil,
        libelle=proposition.libelle,
        famille=proposition.famille,
        code_competence=code,
        proposal_id=proposition.id,
        note=(
            f"Proposition approuvée : {proposition.libelle}"
            + (f" → compétence {code}" if code else "")
        ),
    )

    proposition.statut = ProposalStatus.APPROVED
    proposition.version_appliquee = version
    proposition.competence_code = code
    proposition.decide_par = str(decide_par.id)
    proposition.decide_le = datetime.now(UTC)
    proposition.motif = (motif or "").strip() or None
    session.flush()

    audit.journaliser_pour(
        session,
        decide_par,
        action="Approbation d'une proposition de catalogue",
        target=str(proposition.id),
        detail=(
            f"Outil « {proposition.libelle} » publié dans le catalogue "
            f"version {version}" + (f", rattaché à la compétence {code}" if code else "") + "."
        ),
    )
    return proposition


def refuser(
    session: Session,
    proposition: CatalogueProposal,
    *,
    decide_par: User,
    motif: str,
) -> CatalogueProposal:
    """Refuse une proposition. Le motif est obligatoire."""
    if proposition.statut != ProposalStatus.PENDING:
        raise PropositionRefusee(
            "Seule une proposition en attente peut être refusée.",
            code="PROPOSITION_DEJA_DECIDEE",
        )
    if not (motif or "").strip():
        raise PropositionRefusee(
            "Un refus doit être motivé : la décision est conservée.",
            code="MOTIF_ABSENT",
        )
    proposition.statut = ProposalStatus.REJECTED
    proposition.decide_par = str(decide_par.id)
    proposition.decide_le = datetime.now(UTC)
    proposition.motif = motif.strip()
    session.flush()

    audit.journaliser_pour(
        session,
        decide_par,
        action="Refus d'une proposition de catalogue",
        target=str(proposition.id),
        detail=f"Outil « {proposition.libelle} » refusé. Motif : {motif.strip()}",
    )
    return proposition


def demander_modification(
    session: Session,
    proposition: CatalogueProposal,
    *,
    decide_par: User,
    motif: str,
) -> CatalogueProposal:
    """Demande une modification : la proposition revient au producteur."""
    if proposition.statut != ProposalStatus.PENDING:
        raise PropositionRefusee(
            "Seule une proposition en attente peut être renvoyée.",
            code="PROPOSITION_DEJA_DECIDEE",
        )
    if not (motif or "").strip():
        raise PropositionRefusee(
            "Une demande de modification doit être motivée.",
            code="MOTIF_ABSENT",
        )
    proposition.statut = ProposalStatus.CHANGES_REQUESTED
    proposition.decide_par = str(decide_par.id)
    proposition.decide_le = datetime.now(UTC)
    proposition.motif = motif.strip()
    session.flush()

    audit.journaliser_pour(
        session,
        decide_par,
        action="Demande de modification d'une proposition de catalogue",
        target=str(proposition.id),
        detail=(
            f"Outil « {proposition.libelle} » renvoyé au producteur. Demande : {motif.strip()}"
        ),
    )
    return proposition


def etat(session: Session) -> dict[str, Any]:
    """État de la veille, pour l'interface d'administration."""
    compte = {
        str(statut): len(
            session.scalars(
                select(CatalogueProposal).where(CatalogueProposal.statut == statut)
            ).all()
        )
        for statut in ProposalStatus
    }
    return {
        "catalogue": catalogue.etat(session),
        "propositions": compte,
        "competences": competences_suivies(session),
    }


def competences_suivies(session: Session) -> list[dict[str, str]]:
    """Compétences **réellement suivies**, que l'administrateur peut viser.

    Le référentiel des compétences est **global** : c'est une référence du
    produit, comme le catalogue des outils. Cette liste permet à l'écran
    de proposer un rattachement réel, sans que le navigateur ait à
    deviner un code : le serveur refuse de toute façon une compétence
    qui n'existe pas.
    """
    lignes = session.execute(
        select(Skill.code, Skill.label, Skill.category).order_by(Skill.label)
    ).all()
    return [
        {"code": str(code), "label": str(label), "category": str(category)}
        for code, label, category in lignes
    ]
