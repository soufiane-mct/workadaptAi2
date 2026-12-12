"""Agent « évaluateur » : composition des mises en situation et des corrigés.

L'agent ne rédige **pas** l'épreuve entière, et surtout pas son barème.
Il compose le contenu libre des questions **ouvertes** que le serveur lui
a proposées : la situation professionnelle dans laquelle la question se
pose, et le corrigé qui sera lu après la correction.

Trois règles, non négociables :

1. **le barème reste au serveur** — la clé de correction, les options, les
   points, les pondérations, les thèmes attendus, le seuil et la correction
   ne sont jamais touchés par l'agent, et il ne les voit même pas ;
2. **rien n'est inventé** — l'agent ne peut composer que les items du
   catalogue reçu ; un item inconnu, un item dupliqué ou un item manquant
   fait refuser la composition entière ;
3. **un refus ne dégrade rien** — l'épreuve déterministe reste exactement
   ce qu'elle était, et le collaborateur voit pourquoi l'agent n'a rien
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
from app.services import examination

#: Nom de l'agent, tel que déclaré au registre.
AGENT = "examiner"

#: Nature de l'artefact produit.
KIND = "epreuve"

#: Clé **privée** du payload qui porte l'identifiant de l'épreuve.
#: Elle commence par « _ » : elle ne part donc jamais vers le fournisseur.
CLE_EVALUATION = "_evaluation"


def _items_vers_payload(items: list[examination.ItemExamen]) -> list[dict[str, Any]]:
    """Catalogue transmis au modèle : uniquement ce qu'il doit composer."""
    return [
        {
            "id": item.id,
            "genre": item.genre,
            "intitule": item.intitule,
            "theme": item.theme,
        }
        for item in items
    ]


def preparer_charge(
    *,
    evaluation: Any,
    programme: dict[str, Any],
    items: list[examination.ItemExamen],
    variante: int = 1,
    donnees_reelles: bool = True,
) -> dict[str, Any]:
    """Charge utile de l'agent, minimisée.

    Elle contient le contexte de l'épreuve — compétence, sujet, niveaux —
    et le catalogue des items à composer. Elle ne contient ni identifiant
    du collaborateur, ni options, ni clé de correction, ni points.

    `donnees_reelles` vaut `True` par défaut : une charge utile est présumée
    contenir des données personnelles tant qu'elle ne déclare pas le
    contraire.
    """
    return {
        "kind": KIND,
        CLE_EVALUATION: str(evaluation.id),
        "methode": str(getattr(evaluation.method, "value", evaluation.method)),
        "competence": programme.get("skillLabel", ""),
        "sujet": programme.get("subject", ""),
        "niveau_actuel": programme.get("levelFrom", 0),
        "niveau_cible": programme.get("levelTo", 0),
        "duree_minutes": int(getattr(evaluation, "duration_minutes", 0) or 0),
        "items": _items_vers_payload(items),
        "variante": max(1, int(variante)),
        "donnees_reelles": donnees_reelles,
    }


def deposer_composition(
    session: Session,
    *,
    evaluation: Any,
    programme: dict[str, Any],
    donnees_reelles: bool = True,
) -> AgentJob:
    """Dépose le travail de composition de l'épreuve dans la file.

    Le travail est idempotent : composer deux fois la même variante ne
    déclenche pas deux appels.
    """
    from app.worker import deposer

    document = dict(getattr(evaluation, "document", {}) or {})
    items = examination.catalogue_composable(document)
    charge = preparer_charge(
        evaluation=evaluation,
        programme=programme,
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
    """Numéro de la variante demandée, compté par le serveur.

    Le client ne choisit pas ce numéro : il demande une épreuve, et le
    serveur détermine s'il s'agit d'une nouvelle variante ou d'un rejeu.
    """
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
    """Applique la composition proposée à l'épreuve visée.

    C'est le pont entre l'artefact d'agent et le domaine Évaluation. Il ne
    décide de rien : la composition est soumise aux invariants du domaine,
    et c'est le domaine qui remplace le document.

    Une composition refusée laisse l'épreuve déterministe **exactement**
    telle qu'elle était.
    """
    from app.services import evaluation

    evaluation_id = str((job.payload or {}).get(CLE_EVALUATION) or "")
    if not evaluation_id:
        raise applicateurs.ApplicationRefusee(
            "Le travail ne porte pas d'épreuve.",
            code="EPREUVE_ABSENTE",
        )
    try:
        evaluation.appliquer_composition(
            session,
            evaluation_id=uuid.UUID(evaluation_id),
            composition=contenu,
            run_id=run_id,
        )
    except ValueError as erreur:
        raise applicateurs.ApplicationRefusee(
            "L'épreuve visée est introuvable.",
            code="EPREUVE_ABSENTE",
        ) from erreur
    except examination.ExamenInvalide as erreur:
        raise applicateurs.ApplicationRefusee(
            str(erreur),
            code=erreur.code,
        ) from erreur
    except evaluation.CompositionRefusee as erreur:
        raise applicateurs.ApplicationRefusee(
            str(erreur),
            code=erreur.code,
        ) from erreur


def incident(session: Session, job: Any, code: str) -> None:
    """Répond à l'absence de production : l'épreuve reste servie.

    L'agent n'a rien produit — appel refusé, sortie non conforme, quota
    atteint, accord retiré. L'épreuve déterministe est alors **préparée**
    et servie telle quelle, et le collaborateur en est informé : le repli
    est **explicite**, jamais silencieux.
    """
    from app.services import evaluation

    evaluation_id = str((job.payload or {}).get(CLE_EVALUATION) or "")
    if not evaluation_id:
        return
    try:
        evaluation.preparer_evaluation_deterministe(
            session,
            evaluation_id=uuid.UUID(evaluation_id),
            motif=code,
        )
    except (ValueError, evaluation.CompositionRefusee):
        return


#: L'applicateur et le gestionnaire d'incident sont enregistrés ici, dans le
#: module de l'agent : le worker ne connaît que le contrat, et le registre
#: reste la source de vérité.
applicateurs.enregistrer(AGENT, applicateur)
applicateurs.enregistrer_incident(AGENT, incident)


def statut(session: Session, evaluation_id: uuid.UUID | str) -> ResultatAgent:
    """État de l'agent évaluateur pour une épreuve."""
    travail = dernier_travail(
        session,
        agent=AGENT,
        kind=KIND,
        theme=str(evaluation_id),
        cle_theme=CLE_EVALUATION,
    )
    return resultat_de(session, travail)


def composition_proposee(session: Session, evaluation_id: uuid.UUID | str) -> dict[str, Any] | None:
    """Composition proposée par l'agent, si elle a été validée."""
    resultat = statut(session, evaluation_id)
    if resultat.contenu is None:
        return None
    return dict(resultat.contenu)


def etat(session: Session, evaluation_id: uuid.UUID | str) -> dict[str, Any]:
    """État complet de l'agent évaluateur, pour l'interface."""
    resultat = statut(session, evaluation_id)
    return {
        "statut": resultat.statut.value,
        "message": statut_lisible(resultat),
        "code_erreur": resultat.code_erreur,
        "job_id": resultat.job_id,
        "termine_le": resultat.termine_le,
        "composition": composition_proposee(session, evaluation_id),
    }


def statut_lisible(resultat: ResultatAgent) -> str:
    """Statut de l'agent, en clair, pour l'interface."""
    if resultat.statut == StatutAgent.NON_DEMANDE:
        return "Aucune composition n'a été demandée à l'agent."
    if resultat.statut == StatutAgent.EN_ATTENTE:
        return "Épreuve en préparation par l'agent."
    if resultat.statut == StatutAgent.EN_COURS:
        return "Épreuve en cours de composition."
    if resultat.statut == StatutAgent.PRET:
        return "Épreuve composée : chaque question ouverte porte sa situation."
    return (
        "Épreuve indisponible : les règles du serveur restent appliquées, "
        "barème et correction inchangés."
    )
