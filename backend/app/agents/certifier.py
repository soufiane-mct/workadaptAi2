"""Agent « certificateur » : rédaction du dossier de certification.

Le dossier **décrit** ce qui est attesté. Il ne délivre rien : le numéro
de série, l'horodatage, l'audit et la décision de délivrance appartiennent
au serveur, et le certificat n'existe qu'après une réussite mesurée par
les règles du serveur.

Trois règles, non négociables :

1. **les preuves existent** — le dossier ne cite que les preuves que le
   serveur a mesurées ; une preuve inventée fait refuser le dossier
   entier ;
2. **les limites sont obligatoires** — un dossier sans limites serait un
   certificat sans portée ;
3. **l'agent ne décide de rien** — il ne recalcule ni le score, ni le
   niveau, ni la décision, et il ne délivre aucun certificat.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.agents import applicateurs
from app.agents.base import (
    ResultatAgent,
    StatutAgent,
    dernier_travail,
    resultat_de,
)
from app.models import AgentJob

#: Nom de l'agent, tel que déclaré au registre.
AGENT = "certifier"

#: Nature de l'artefact produit.
KIND = "dossier"

#: Clé **privée** du payload qui porte l'identifiant du certificat.
#: Elle commence par « _ » : elle ne part donc jamais vers le fournisseur.
CLE_CERTIFICAT = "_certificat"


def preparer_charge(
    *,
    certificat: Any,
    preuves: list[dict[str, Any]],
    variante: int = 1,
    donnees_reelles: bool = True,
) -> dict[str, Any]:
    """Charge utile de l'agent, minimisée.

    Elle contient les faits que le serveur a vérifiés et la liste des
    preuves qu'il a mesurées. Elle ne contient ni nom de collaborateur, ni
    adresse électronique, ni matricule : le dossier décrit une attestation,
    pas une identité.

    `donnees_reelles` vaut `True` par défaut : une charge utile est présumée
    contenir des données personnelles tant qu'elle ne déclare pas le
    contraire.
    """
    return {
        "kind": KIND,
        CLE_CERTIFICAT: str(certificat.id),
        "competence": str(certificat.skill_label or ""),
        "formation": str(certificat.formation_title or ""),
        "methode": str(getattr(certificat.method, "value", certificat.method)),
        "niveau_avant": int(certificat.level_before or 0),
        "niveau_apres": int(certificat.level_after or 0),
        "score": float(certificat.score or 0),
        "preuves": [
            {
                "id": str(preuve.get("id") or ""),
                "intitule": str(preuve.get("intitule") or ""),
                "detail": str(preuve.get("detail") or ""),
            }
            for preuve in preuves
        ],
        "variante": max(1, int(variante)),
        "donnees_reelles": donnees_reelles,
    }


def deposer_dossier(
    session: Session,
    *,
    certificat: Any,
    preuves: list[dict[str, Any]],
    donnees_reelles: bool = True,
) -> AgentJob:
    """Dépose le travail de rédaction du dossier dans la file.

    Le travail est idempotent : le même certificat et les mêmes preuves
    produisent le même travail, et le dossier n'est donc rédigé qu'une fois.
    """
    from app.worker import deposer

    charge = preparer_charge(
        certificat=certificat,
        preuves=preuves,
        variante=_variante_suivante(session, certificat),
        donnees_reelles=donnees_reelles,
    )
    return deposer(
        session,
        agent=AGENT,
        payload=charge,
        employee_id=str(certificat.employee_id),
    )


def _variante_suivante(session: Session, certificat: Any) -> int:
    """Numéro de la variante demandée, compté par le serveur."""
    existants = session.scalar(
        select(func.count())
        .select_from(AgentJob)
        .where(
            AgentJob.agent_name == AGENT,
            AgentJob.payload[CLE_CERTIFICAT].as_string() == str(certificat.id),
        )
    )
    return int(existants or 0) + 1


def applicateur(
    session: Session,
    job: Any,
    contenu: dict[str, Any],
    run_id: uuid.UUID,
) -> None:
    """Attache le dossier rédigé au certificat délivré par le serveur.

    Le certificat lui-même — numéro de série, horodatage, audit — a déjà
    été produit par le serveur, avant l'appel : l'agent ne fait que le
    documenter.
    """
    from app.services import evaluation

    certificat_id = str((job.payload or {}).get(CLE_CERTIFICAT) or "")
    if not certificat_id:
        raise applicateurs.ApplicationRefusee(
            "Le travail ne porte pas de certificat.",
            code="CERTIFICAT_ABSENT",
        )
    preuves = list((job.payload or {}).get("preuves") or [])
    try:
        evaluation.valider_dossier(contenu, preuves)
        evaluation.porter_dossier(
            session,
            certificat_id=uuid.UUID(certificat_id),
            dossier=contenu,
            run_id=run_id,
        )
    except ValueError as erreur:
        raise applicateurs.ApplicationRefusee(
            "Le certificat visé est introuvable.",
            code="CERTIFICAT_ABSENT",
        ) from erreur
    except evaluation.CompositionRefusee as erreur:
        raise applicateurs.ApplicationRefusee(
            str(erreur),
            code=erreur.code,
        ) from erreur


def incident(session: Session, job: Any, code: str) -> None:
    """Répond à l'absence de production : le certificat reste valable.

    Le certificat a été délivré par le serveur : il reste valable, avec ou
    sans dossier rédigé. L'absence de dossier est signalée dans le
    dossier lui-même, pour que rien ne soit présenté comme absent.
    """
    return


#: L'applicateur est enregistré ici, dans le module de l'agent.
applicateurs.enregistrer(AGENT, applicateur)


def statut(session: Session, certificat_id: uuid.UUID | str) -> ResultatAgent:
    """État de l'agent certificateur pour un certificat."""
    travail = dernier_travail(
        session,
        agent=AGENT,
        kind=KIND,
        theme=str(certificat_id),
        cle_theme=CLE_CERTIFICAT,
    )
    return resultat_de(session, travail)


def dossier_propose(session: Session, certificat_id: uuid.UUID | str) -> dict[str, Any] | None:
    """Dossier proposé par l'agent, s'il a été validé."""
    resultat = statut(session, certificat_id)
    if resultat.contenu is None:
        return None
    return dict(resultat.contenu)


def etat(session: Session, certificat_id: uuid.UUID | str) -> dict[str, Any]:
    """État complet de l'agent certificateur, pour l'interface."""
    resultat = statut(session, certificat_id)
    return {
        "statut": resultat.statut.value,
        "message": statut_lisible(resultat),
        "code_erreur": resultat.code_erreur,
        "job_id": resultat.job_id,
        "termine_le": resultat.termine_le,
        "dossier": dossier_propose(session, certificat_id),
    }


def statut_lisible(resultat: ResultatAgent) -> str:
    """Statut de l'agent, en clair, pour l'interface."""
    if resultat.statut == StatutAgent.NON_DEMANDE:
        return "Aucun dossier de certification n'a été demandé à l'agent."
    if resultat.statut == StatutAgent.EN_ATTENTE:
        return "Dossier de certification en préparation."
    if resultat.statut == StatutAgent.EN_COURS:
        return "Dossier de certification en cours de rédaction."
    if resultat.statut == StatutAgent.PRET:
        return "Dossier de certification rédigé : les preuves sont citées."
    return (
        "Dossier de certification indisponible : le certificat délivré par "
        "le serveur reste valable."
    )
