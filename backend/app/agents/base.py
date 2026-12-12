"""Socle commun des agents : statut, trace et lecture des artefacts.

Un agent produit un **contenu**. Il ne décide de rien : ni d'un niveau,
ni d'un seuil, ni d'un écart, ni d'un statut d'observation. Ce module
expose les briques que tous les agents partagent, sans leur donner de
pouvoir.

Trois règles y sont inscrites :

1. **le statut est visible** — un travail en attente est dit « en
   attente », jamais présenté comme un résultat ;
2. **la source n'est jamais modifiée** — l'agent lit, il n'écrit pas dans
   la source ; une relance d'entretien est un *produit*, pas une
   correction de la réponse ;
3. **l'artefact est la seule sortie** — ce qui est stocké a été validé par
   le schéma puis vérifié par le serveur (citations recalculées).
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AgentArtifact, AgentJob
from app.models.enums import AgentJobStatus


class StatutAgent(StrEnum):
    """État d'un agent, tel que l'interface le voit.

    Ces états sont ceux du **collaborateur**, pas ceux de la file : un
    travail « en attente » n'est pas un échec, et un travail « en cours »
    n'est pas encore un résultat.
    """

    #: Aucun travail déposé : l'agent n'a pas été sollicité.
    NON_DEMANDE = "NON_DEMANDE"
    #: Travail déposé, en attente du worker.
    EN_ATTENTE = "EN_ATTENTE"
    #: Le worker traite le travail en ce moment.
    EN_COURS = "EN_COURS"
    #: Travail terminé, sortie validée et disponible.
    PRET = "PRET"
    #: Travail terminé sans résultat exploitable (échec, refus, quota).
    INDISPONIBLE = "INDISPONIBLE"


#: Correspondance entre l'état de la file et l'état vu par le collaborateur.
_STATUTS_JOB: dict[AgentJobStatus, StatutAgent] = {
    AgentJobStatus.PENDING: StatutAgent.EN_ATTENTE,
    AgentJobStatus.RUNNING: StatutAgent.EN_COURS,
    AgentJobStatus.SUCCEEDED: StatutAgent.PRET,
    AgentJobStatus.FAILED: StatutAgent.INDISPONIBLE,
    AgentJobStatus.CANCELLED: StatutAgent.INDISPONIBLE,
}


@dataclass(frozen=True)
class ResultatAgent:
    """Ce que l'interface sait d'un agent à un instant donné."""

    #: État de l'agent.
    statut: StatutAgent
    #: Contenu produit, s'il existe et s'il a été validé.
    contenu: dict[str, Any] | None = None
    #: Code d'erreur, sans contenu ni donnée personnelle.
    code_erreur: str | None = None
    #: Date de fin du travail, si le travail est terminé.
    termine_le: str | None = None
    #: Identifiant du travail, pour la traçabilité.
    job_id: str | None = None


def statut_de(job: AgentJob | None) -> StatutAgent:
    """État d'un travail, vu par le collaborateur."""
    if job is None:
        return StatutAgent.NON_DEMANDE
    return _STATUTS_JOB.get(job.status, StatutAgent.INDISPONIBLE)


def artefact_de(session: Session, job: AgentJob | None) -> AgentArtifact | None:
    """Artefact produit par un travail, s'il existe.

    L'artefact n'est cherché que pour un travail **réussi** : un travail
    en échec n'a pas produit de contenu, et il ne doit pas laisser croire
    qu'un contenu existe.
    """
    if job is None or job.status != AgentJobStatus.SUCCEEDED:
        return None
    if job.run_id is None:
        return None
    return session.scalar(
        select(AgentArtifact).where(AgentArtifact.run_id == job.run_id)
    )


def resultat_de(session: Session, job: AgentJob | None) -> ResultatAgent:
    """État complet d'un agent, pour l'interface.

    Le contenu n'est renvoyé que s'il a été **validé** : il est lu dans
    l'artefact, donc il a déjà passé le schéma strict et le contrôle des
    citations.
    """
    if job is None:
        return ResultatAgent(statut=StatutAgent.NON_DEMANDE)

    artefact = artefact_de(session, job)
    contenu = dict(artefact.content) if artefact is not None else None
    termine_le = job.run_id is not None and job.status in (
        AgentJobStatus.SUCCEEDED,
        AgentJobStatus.FAILED,
        AgentJobStatus.CANCELLED,
    )
    return ResultatAgent(
        statut=statut_de(job),
        contenu=contenu,
        code_erreur=job.error_code,
        termine_le=job.updated_at.isoformat() if termine_le else None,
        job_id=str(job.id),
    )


def dernier_travail(
    session: Session,
    *,
    agent: str,
    employee_id: str | None = None,
    kind: str | None = None,
    theme: str | None = None,
    cle_theme: str = "theme",
) -> AgentJob | None:
    """Dernier travail d'un agent, pour un collaborateur.

    Le tri se fait sur la date de dépôt, pas sur la date de fin : c'est le
    dernier travail **demandé** qui intéresse l'interface, même s'il est
    encore en attente.

    Le filtre par thème porte sur la charge utile : un travail en attente
    n'a pas encore de contenu, et c'est la charge utile qui dit de quel
    thème il s'agit.

    `cle_theme` permet de désigner une autre clé de la charge utile. Les
    agents dont le discriminant est une donnée de **gouvernance** — un
    identifiant de demande, par exemple — le rangent dans une clé privée,
    qui ne part jamais vers le fournisseur.
    """
    requete = select(AgentJob).where(AgentJob.agent_name == agent)
    if employee_id is not None:
        requete = requete.where(AgentJob.employee_id == employee_id)
    if kind is not None:
        requete = requete.where(AgentJob.payload["kind"].as_string() == kind)
    if theme is not None:
        requete = requete.where(AgentJob.payload[cle_theme].as_string() == theme)
    return session.scalar(requete.order_by(AgentJob.created_at.desc()).limit(1))


def identifiant_employe(payload: dict[str, Any]) -> str | None:
    """Collaborateur visé par une charge utile, s'il y en a un."""
    valeur = payload.get("employee_id")
    return str(valeur) if valeur else None


def empreinte_court(valeur: str) -> str:
    """Empreinte courte et stable d'un contenu, pour la traçabilité."""
    import hashlib

    return hashlib.sha256(valeur.encode("utf-8")).hexdigest()[:12]


def identifiant_travail() -> str:
    """Identifiant de travail, lisible dans un journal."""
    return uuid.uuid4().hex[:12]
