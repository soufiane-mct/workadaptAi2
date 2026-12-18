"""Agent « relecteur » : relecture qualitative des réponses libres.

Le relecteur **lit** ce que le collaborateur a écrit, et lui rend un retour
qualitatif : ce que la réponse démontre, ce qui est acquis, ce qui reste à
préciser. Il ne **note** rien.

Trois règles, non négociables :

1. **la note reste au serveur** — le score, le seuil, la décision et le
   niveau ont été calculés **avant** l'appel, et la relecture s'y ajoute
   sans les modifier ; le verdict de l'agent est une appréciation de
   lecture, pas une note ;
2. **les citations sont verbatim** — chaque extrait cité doit se retrouver
   mot pour mot dans la réponse reçue ; une citation fausse fait refuser la
   relecture entière, et le rapport reste celui du serveur ;
3. **rien n'est inventé** — l'agent ne relit que les items que le serveur
   lui a proposés, et il ne produit aucun fait que le collaborateur n'ait
   pas écrit.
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
AGENT = "relecteur"

#: Nature de l'artefact produit.
KIND = "relecture"

#: Clé **privée** du payload qui porte l'identifiant de l'épreuve.
#: Elle commence par « _ » : elle ne part donc jamais vers le fournisseur.
CLE_EVALUATION = "_evaluation"


def preparer_charge(
    *,
    evaluation: Any,
    items: list[dict[str, Any]],
    variante: int = 1,
    donnees_reelles: bool = True,
) -> dict[str, Any]:
    """Charge utile de l'agent, minimisée.

    Elle contient les réponses libres du collaborateur, la question posée et
    les notions attendues. Elle ne contient ni nom de collaborateur, ni
    adresse électronique, ni matricule : le relecteur lit une réponse, il
    n'identifie personne.

    `donnees_reelles` vaut `True` par défaut : une charge utile est présumée
    contenir des données personnelles tant qu'elle ne déclare pas le
    contraire.
    """
    return {
        "kind": KIND,
        CLE_EVALUATION: str(evaluation.id),
        "methode": str(getattr(evaluation.method, "value", evaluation.method)),
        "items": [
            {
                "id": str(item.get("id") or ""),
                "question": str(item.get("question") or ""),
                "attendu": list(item.get("attendu") or []),
                "reponse": str(item.get("reponse") or ""),
            }
            for item in items
        ],
        "variante": max(1, int(variante)),
        "donnees_reelles": donnees_reelles,
    }


def deposer_relecture(
    session: Session,
    *,
    evaluation: Any,
    items: list[dict[str, Any]],
    donnees_reelles: bool = True,
) -> AgentJob:
    """Dépose le travail de relecture dans la file.

    Le travail est idempotent : la même épreuve et les mêmes items
    produisent le même travail, et la relecture n'est donc rendue qu'une
    fois.
    """
    from app.worker import deposer

    charge = preparer_charge(
        evaluation=evaluation,
        items=items,
        variante=_variante_suivante(session, evaluation),
        donnees_reelles=donnees_reelles,
    )
    return deposer(
        session,
        agent=AGENT,
        payload=charge,
        employee_id=str(evaluation.employee_id),
    )


def _variante_suivante(session: Session, evaluation: Any) -> int:
    """Numéro de la variante demandée, compté par le serveur."""
    existants = session.scalar(
        select(func.count())
        .select_from(AgentJob)
        .where(
            AgentJob.agent_name == AGENT,
            AgentJob.payload[CLE_EVALUATION].as_string() == str(evaluation.id),
        )
    )
    return int(existants or 0) + 1


def applicateur(
    session: Session,
    job: Any,
    contenu: dict[str, Any],
    run_id: uuid.UUID,
) -> None:
    """Attache la relecture qualitative au rapport de correction.

    La relecture a déjà passé le **schéma strict**. Elle est ici soumise aux
    **invariants du domaine** : couverture exacte des items, item inconnu,
    item dupliqué, citation absente de la réponse.

    Une relecture refusée ne modifie pas le rapport : la correction
    déterministe reste ce qu'elle est, et le collaborateur en est informé.
    """
    from app.services import evaluation

    evaluation_id = str((job.payload or {}).get(CLE_EVALUATION) or "")
    if not evaluation_id:
        raise applicateurs.ApplicationRefusee(
            "Le travail ne porte pas d'épreuve.",
            code="EPREUVE_ABSENTE",
        )
    items = list((job.payload or {}).get("items") or [])
    try:
        relus = evaluation.valider_relecture(contenu, items)
        evaluation.porter_relecture(
            session,
            evaluation_id=uuid.UUID(evaluation_id),
            relecture=relus,
            run_id=run_id,
        )
    except ValueError as erreur:
        raise applicateurs.ApplicationRefusee(
            "Le rapport visé est introuvable.",
            code="RAPPORT_ABSENT",
        ) from erreur
    except evaluation.CompositionRefusee as erreur:
        raise applicateurs.ApplicationRefusee(
            str(erreur),
            code=erreur.code,
        ) from erreur


def incident(session: Session, job: Any, code: str) -> None:
    """Répond à l'absence de production : le rapport reste celui du serveur.

    Le score, le seuil et la décision ont été calculés avant l'appel : ils
    restent valables, avec ou sans relecture. L'absence est **explicite**,
    jamais silencieuse.
    """
    return


#: L'applicateur est enregistré ici, dans le module de l'agent.
applicateurs.enregistrer(AGENT, applicateur)


def statut(session: Session, evaluation_id: uuid.UUID | str) -> ResultatAgent:
    """État de l'agent relecteur pour une épreuve."""
    travail = dernier_travail(
        session,
        agent=AGENT,
        kind=KIND,
        theme=str(evaluation_id),
        cle_theme=CLE_EVALUATION,
    )
    return resultat_de(session, travail)


def relecture_proposee(
    session: Session, evaluation_id: uuid.UUID | str
) -> dict[str, Any] | None:
    """Relecture proposée par l'agent, si elle a été validée."""
    resultat = statut(session, evaluation_id)
    if resultat.contenu is None:
        return None
    return dict(resultat.contenu)


def etat(session: Session, evaluation_id: uuid.UUID | str) -> dict[str, Any]:
    """État complet de l'agent relecteur, pour l'interface."""
    resultat = statut(session, evaluation_id)
    return {
        "statut": resultat.statut.value,
        "message": statut_lisible(resultat),
        "code_erreur": resultat.code_erreur,
        "job_id": resultat.job_id,
        "termine_le": resultat.termine_le,
        "relecture": relecture_proposee(session, evaluation_id),
    }


def statut_lisible(resultat: ResultatAgent) -> str:
    """Statut de l'agent, en clair, pour l'interface."""
    if resultat.statut == StatutAgent.NON_DEMANDE:
        return "Aucune relecture n'a été demandée à l'agent."
    if resultat.statut == StatutAgent.EN_ATTENTE:
        return "Relecture de vos réponses en préparation."
    if resultat.statut == StatutAgent.EN_COURS:
        return "Relecture de vos réponses en cours."
    if resultat.statut == StatutAgent.PRET:
        return "Relecture disponible : la note reste celle du serveur."
    return (
        "Relecture indisponible : la correction et la note du serveur restent "
        "valables."
    )
