"""Conversation du tuteur IA : des tours conservés, une session reprenable.

Le tuteur n'est pas une démonstration : c'est une **conversation**. Elle
doit survivre à un rechargement de page, à un changement de poste, à un
redémarrage du worker. C'est pourquoi chaque tour est une ligne en base,
et non un état porté par le navigateur.

Quatre règles y sont inscrites :

1. **deux rôles, une conversation** — ce que le collaborateur a dit et ce
   que le tuteur a répondu sont conservés séparément, dans l'ordre ;
2. **la conversation est rattachée à une unité** — c'est elle qui donne au
   tuteur le contexte de la leçon qu'il doit expliquer ; reprendre une
   formation, c'est reprendre la conversation exactement là où elle
   s'était arrêtée ;
3. **le tuteur ne décide rien** — un tour peut porter un signal de
   compréhension, et **jamais** un niveau : la maîtrise se prouve par une
   évaluation, et l'évaluation appartient au serveur ;
4. **rien n'est inventé** — le collaborateur ne peut parler que d'une
   unité qui existe dans son parcours, et le tuteur ne peut répondre que
   d'un travail qui vise cette unité.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import TutorTurn

#: Rôle du collaborateur dans la conversation.
ROLE_COLLABORATEUR = "COLLABORATEUR"

#: Rôle du tuteur dans la conversation.
ROLE_TUTEUR = "TUTEUR"

#: Signaux de compréhension que le tuteur peut produire.
#:
#: Ce sont des **signaux**, pas des niveaux : ils pilotent la progression
#: de la conversation, et ne sont jamais repris comme une évaluation.
COMPREHENSIONS = ("FAIBLE", "PARTIELLE", "SOLIDE")

#: Nombre maximal de tours transmis au modèle, pour borner la charge.
#: Les tours les plus **récents** sont conservés : ce sont eux qui portent
#: le fil de la conversation.
TOURS_MAXIMAUX = 20


def historique(
    session: Session,
    request_id: uuid.UUID,
    unit_id: str,
    *,
    maximum: int = TOURS_MAXIMAUX,
) -> list[TutorTurn]:
    """Tours d'une conversation, du plus ancien au plus récent.

    La lecture est **complète** : le tuteur doit voir ce qui a été dit,
    pas seulement le dernier échange.

    L'ordre vient du **rang** du tour, pas de sa date : deux tours écrits
    dans la même transaction portent la même date, et c'est le rang qui
    dit lequel vient d'abord.
    """
    return list(
        session.scalars(
            select(TutorTurn)
            .where(
                TutorTurn.request_id == request_id,
                TutorTurn.unit_id == unit_id,
            )
            .order_by(TutorTurn.sequence.asc())
        ).all()
    )


def historique_recents(
    session: Session,
    request_id: uuid.UUID,
    unit_id: str,
    *,
    maximum: int = TOURS_MAXIMAUX,
) -> list[TutorTurn]:
    """ Tours récents d'une conversation, pour la charge utile du modèle.

    Seuls les tours les plus récents sont transmis : la charge utile doit
    rester bornée, et le fil de la conversation est toujours dans ses
    derniers tours.
    """
    tours = historique(session, request_id, unit_id)
    return tours[-max(1, maximum) :]


def rang_suivant(session: Session, request_id: uuid.UUID, unit_id: str) -> int:
    """Rang du prochain tour dans une conversation.

    Le rang est **calculé par le serveur** : il continue la conversation
    existante, et ne repart jamais de zéro. C'est lui qui porte l'ordre
    des tours — la date de création étant celle de la transaction, elle
    ne peut pas départager deux tours écrits au même moment.
    """
    dernier = session.scalar(
        select(func.max(TutorTurn.sequence)).where(
            TutorTurn.request_id == request_id,
            TutorTurn.unit_id == unit_id,
        )
    )
    return int(dernier or 0) + 1


def enregistrer_tour(
    session: Session,
    *,
    request_id: uuid.UUID,
    employee_id: str,
    unit_id: str,
    role: str,
    contenu: str,
    indices: list[str] | None = None,
    exercice_supplementaire: dict[str, Any] | None = None,
    comprehension: str | None = None,
    agent_run_id: uuid.UUID | None = None,
) -> TutorTurn:
    """Conserve un tour de conversation.

    Le rôle est **contrôlé** : seuls `COLLABORATEUR` et `TUTEUR` sont
    acceptés. Le signal de compréhension est normalisé : une valeur hors
    nomenclature est simplement **abandonnée**, jamais stockée.
    """
    if role not in (ROLE_COLLABORATEUR, ROLE_TUTEUR):
        raise ValueError(f"Rôle de conversation inconnu : « {role} ».")
    signal = str(comprehension or "").strip().upper() or None
    if signal is not None and signal not in COMPREHENSIONS:
        signal = None
    tour = TutorTurn(
        request_id=request_id,
        employee_id=str(employee_id),
        unit_id=str(unit_id),
        sequence=rang_suivant(session, request_id, str(unit_id)),
        role=role,
        contenu=str(contenu or "").strip(),
        indices=[str(item).strip() for item in (indices or []) if str(item).strip()],
        exercice_supplementaire=exercice_supplementaire,
        comprehension=signal,
        agent_run_id=agent_run_id,
    )
    session.add(tour)
    session.flush()
    return tour


def tour_vers_schema(tour: TutorTurn) -> dict[str, Any]:
    """Tour de conversation, prêt à être affiché."""
    return {
        "id": str(tour.id),
        "unit_id": tour.unit_id,
        "role": tour.role,
        "contenu": tour.contenu,
        "indices": list(tour.indices or []),
        "exercice_supplementaire": tour.exercice_supplementaire,
        "comprehension": tour.comprehension,
        "agent_run_id": str(tour.agent_run_id) if tour.agent_run_id else None,
        "at": tour.created_at.isoformat() if tour.created_at else None,
    }


def contexte_unite(programme: dict[str, Any], unit_id: str) -> dict[str, Any]:
    """Contexte d'une unité, pour le tuteur.

    Il porte l'unité, son objectif, ses notions, et l'exercice quand le
    format en porte un. Il ne contient **aucune** donnée personnelle : le
    tuteur parle de la leçon, pas de la personne.
    """
    from app.services import curriculum, training_content

    brute = training_content.program_unit(programme, unit_id)
    if brute is None:
        return {}
    format = str(programme.get("format") or "")
    champ_titre = curriculum.CHAMP_TITRE.get(format, "title")
    champ_objectif = curriculum.CHAMP_OBJECTIF.get(format)
    exercice = brute.get("exercise")
    if not isinstance(exercice, dict):
        exercice = None
    return {
        "id": str(unit_id),
        "titre": str(brute.get(champ_titre) or ""),
        "objectif": str(brute.get(champ_objectif, "") if champ_objectif else ""),
        "notions": list(training_content.unit_notions(programme, unit_id)),
        "exercice": exercice,
        "socraticPrompts": list(brute.get("socraticPrompts") or []),
        "explanationLevels": list(brute.get("explanationLevels") or []),
        "minutes": int(brute.get("estimatedMinutes") or 0),
    }
