"""Agent « formateur » : curriculum réellement nouveau et personnalisé.

Le formateur ne réécrit pas un parcours : il **compose** un parcours à
partir d'un catalogue d'unités déjà rédigées par le serveur. Il choisit
les unités, les ordonne, les reformule pour le collaborateur, et dit
pourquoi chacune est là.

Quatre règles, non négociables :

1. **le serveur reste l'autorité** — le volume, le seuil, les questions,
   les critères de validation et la validité du parcours sont calculés par
   le serveur ; l'agent n'en décide aucun ;
2. **rien n'est inventé** — l'agent ne peut citer qu'une ancre du
   catalogue ; une ancre inconnue fait rejeter le plan entier ;
3. **une raison par unité** — c'est ce que le collaborateur lit, et ce qui
   distingue un curriculum personnalisé d'un curriculum réordonné ;
4. **un plan refusé ne remplace rien** — le parcours déterministe reste
   en place, et le statut affiché explique pourquoi l'agent n'a rien
   produit.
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
from app.services import curriculum

#: Nom de l'agent, tel que déclaré au registre.
AGENT = "trainer"

#: Nature de l'artefact produit.
KIND = "programme"

#: Nombre minimal d'unités que le serveur accepte dans un plan. L'invariant
#: appartient au **domaine** : il est appliqué après coup, et un plan plus
#: court est refusé.
UNITES_MINIMALES = curriculum.UNITES_MINIMALES

#: Clé **privée** du payload qui porte l'identifiant de la demande.
#: Elle commence par « _ » : elle ne part donc jamais vers le fournisseur,
#: et elle sert à retrouver le travail correspondant à une demande.
CLE_DEMANDE = "_demande"


def _ancres_vers_payload(ancres: list[curriculum.Ancre]) -> list[dict[str, Any]]:
    """Catalogue transmis au modèle : uniquement ce qu'il doit choisir."""
    return [
        {
            "id": ancre.id,
            "titre": ancre.titre,
            "objectif": ancre.objectif,
            "notions": ancre.notions,
            "minutes": ancre.minutes,
        }
        for ancre in ancres
    ]


def preparer_charge(
    *,
    demande: Any,
    programme: dict[str, Any],
    ancres: list[curriculum.Ancre],
    minutes_cible: int,
    ecart_niveau: int,
    justifiee: str = "",
    outils: list[str] | None = None,
    variante: int = 1,
    donnees_reelles: bool = True,
) -> dict[str, Any]:
    """Charge utile de l'agent, minimisée.

    Elle contient ce que le serveur sait déjà de la demande, et le
    catalogue d'ancres que l'agent doit composer. Elle ne contient ni
    identifiant du collaborateur, ni barème, ni questions : le modèle n'a
    rien à faire de ces éléments.

    Les niveaux sont des **pourcentages** : `niveau_actuel` et
    `niveau_cible` sont des pourcentages, `ecart_niveau` est la différence
    de points que le parcours doit couvrir.

    `variante` est le numéro de tentative : il est calculé par le serveur,
    jamais reçu du client. Il permet de demander une **autre** composition
    du même parcours — la même variante, elle, produit toujours le même
    curriculum.

    `donnees_reelles` vaut `True` par défaut : une charge utile est présumée
    contenir des données personnelles tant qu'elle ne déclare pas le
    contraire.
    """
    return {
        "kind": KIND,
        CLE_DEMANDE: str(demande.id),
        "format": str(getattr(demande.format, "value", demande.format)),
        "competence": programme.get("skillLabel", ""),
        "competence_code": programme.get("skillCode", ""),
        "sujet": programme.get("subject", ""),
        "niveau_actuel": programme.get("levelFrom", 0),
        "niveau_cible": programme.get("levelTo", 0),
        "ecart_niveau": max(0, int(ecart_niveau)),
        "justification": justifiee,
        "outils": list(outils or []),
        "ancres": _ancres_vers_payload(ancres),
        "minutes_cible": minutes_cible,
        "unites_minimales": UNITES_MINIMALES,
        "variante": max(1, int(variante)),
        "donnees_reelles": donnees_reelles,
    }


def deposer_regeneration(
    session: Session,
    *,
    demande: Any,
    programme: dict[str, Any],
    donnees_reelles: bool = True,
) -> Any:
    """Dépose le travail de composition du curriculum dans la file.

    Le travail est idempotent : composer deux fois la **même** variante ne
    déclenche pas deux appels. Le numéro de variante est compté par le
    serveur : une nouvelle demande de composition produit une variante
    nouvelle, donc un travail nouveau.
    """
    from app.worker import deposer

    ancres = curriculum.ancres_du_programme(programme)
    minutes_cible = curriculum.minutes_cible_du_programme(programme)
    ecart_niveau = max(
        0,
        int(programme.get("levelTo") or 0) - int(programme.get("levelFrom") or 0),
    )
    charge = preparer_charge(
        demande=demande,
        programme=programme,
        ancres=ancres,
        minutes_cible=minutes_cible,
        ecart_niveau=ecart_niveau,
        justifiee=str(demande.justification or ""),
        variante=_variante_suivante(session, demande),
        donnees_reelles=donnees_reelles,
    )
    return deposer(
        session,
        agent=AGENT,
        payload=charge,
        employee_id=str(demande.employee_id),
    )


def _variante_suivante(session: Session, demande: Any) -> int:
    """Numéro de la variante demandée, compté par le serveur.

    Le client ne choisit pas ce numéro : il demande une recomposition, et
    le serveur détermine s'il s'agit d'une nouvelle variante ou d'un
    rejeu de la précédente.
    """
    existants = session.scalar(
        select(func.count())
        .select_from(AgentJob)
        .where(
            AgentJob.agent_name == AGENT,
            AgentJob.payload[CLE_DEMANDE].as_string() == str(demande.id),
        )
    )
    return int(existants or 0) + 1


def applicateur(
    session: Session,
    job: Any,
    contenu: dict[str, Any],
    run_id: uuid.UUID,
) -> None:
    """Applique le plan produit au parcours de la demande visée.

    C'est le pont entre l'artefact d'agent et le domaine Formation. Il ne
    décide de rien : il transmet le plan au service de domaine, qui en
    vérifie les invariants et remplace le parcours si — et seulement si —
    le plan est valide.

    Un plan refusé laisse le parcours déterministe **exactement** tel quel.
    """
    from app.services import training

    request_id = str((job.payload or {}).get(CLE_DEMANDE) or "")
    if not request_id:
        raise applicateurs.ApplicationRefusee(
            "Le travail ne porte pas de demande de formation.",
            code="DEMANDE_ABSENTE",
        )
    try:
        training.appliquer_plan(
            session,
            request_id=uuid.UUID(request_id),
            plan=contenu,
            run_id=run_id,
        )
    except training.UnknownRequest as erreur:
        raise applicateurs.ApplicationRefusee(
            "La demande de formation visée est introuvable.",
            code="DEMANDE_ABSENTE",
        ) from erreur
    except curriculum.CurriculumInvalide as erreur:
        raise applicateurs.ApplicationRefusee(
            str(erreur),
            code=erreur.code,
        ) from erreur


#: L'applicateur est enregistré ici, dans le module de l'agent : le worker
#: ne connaît que le contrat, et le registre reste la source de vérité.
applicateurs.enregistrer(AGENT, applicateur)


def statut(session: Session, request_id: uuid.UUID | str) -> ResultatAgent:
    """État de l'agent formateur pour une demande."""
    travail = dernier_travail(
        session,
        agent=AGENT,
        kind=KIND,
        theme=str(request_id),
        cle_theme=CLE_DEMANDE,
    )
    return resultat_de(session, travail)


def plan_propose(session: Session, request_id: uuid.UUID | str) -> dict[str, Any] | None:
    """Plan proposé par l'agent, s'il en a produit un.

    Le plan n'est renvoyé que s'il a été validé par le serveur : c'est
    l'artefact, donc une sortie qui a passé le schéma strict et le
    contrôle des ancres.
    """
    resultat = statut(session, request_id)
    if resultat.contenu is None:
        return None
    return dict(resultat.contenu)


def etat(session: Session, request_id: uuid.UUID | str) -> dict[str, Any]:
    """État complet de l'agent formateur, pour l'interface."""
    resultat = statut(session, request_id)
    return {
        "statut": resultat.statut.value,
        "message": statut_lisible(resultat),
        "code_erreur": resultat.code_erreur,
        "job_id": resultat.job_id,
        "termine_le": resultat.termine_le,
        "plan": plan_propose(session, request_id),
    }


def statut_lisible(resultat: ResultatAgent) -> str:
    """Statut de l'agent, en clair, pour l'interface."""
    if resultat.statut == StatutAgent.NON_DEMANDE:
        return "Aucun curriculum n'a été demandé à l'agent."
    if resultat.statut == StatutAgent.EN_ATTENTE:
        return "Curriculum en préparation par l'agent."
    if resultat.statut == StatutAgent.EN_COURS:
        return "Curriculum en cours de composition."
    if resultat.statut == StatutAgent.PRET:
        return "Curriculum composé : chaque unité porte sa justification."
    return (
        "Curriculum indisponible : le parcours déterministe reste appliqué."
    )
