"""Agent « tuteur » : la conversation réelle avec le collaborateur.

Le tuteur n'est pas une démonstration de dialogue : c'est un **échange**.
Le collaborateur écrit, le tuteur répond, et la conversation se poursuit
unité par unité.

Cinq règles y sont inscrites :

1. **le contexte vient du serveur** — l'unité, son objectif, ses notions et
   son exercice sont ceux du parcours ; le tuteur ne les invente pas ;
2. **la conversation est reprise, pas recommencée** — l'historique des
   tours est transmis au modèle, et chaque tour est conservé en base ;
3. **jamais de niveau** — le tuteur produit un **signal** de
   compréhension, qui sert à piloter la progression ; il ne dit jamais
   quel est le niveau du collaborateur, et le serveur ne lit jamais ce
   signal comme une évaluation ;
4. **la session est attachée à une unité** — le tuteur ne peut répondre
   que d'un travail qui vise une unité existante du parcours ;
5. **un refus ne dégrade rien** — le collaborateur voit alors ce qu'il a
   écrit, et l'absence de réponse est journalisée.

La charge utile porte les mots du collaborateur : elle est donc présumée
contenir des données personnelles, et le garde-fou de confidentialité
s'applique comme pour tout autre agent.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.orm import Session

from app.agents import applicateurs
from app.agents.base import (
    ResultatAgent,
    StatutAgent,
    dernier_travail,
    resultat_de,
)
from app.services import tutor

#: Nom technique de l'agent, tel qu'il apparaît dans la file de travaux.
AGENT = "tuteur"

#: Nature du travail, pour le retrouver dans la file.
KIND = "tuteur"

#: Clé **privée** du payload qui porte l'identifiant de la demande.
CLE_DEMANDE = "_demande"

#: Clé **privée** du payload qui porte l'identifiant de l'unité.
CLE_UNITE = "_unite"


def preparer_charge(
    *,
    demande: Any,
    unite: dict[str, Any],
    historique: list[dict[str, Any]],
    message: str,
    exercice: dict[str, Any] | None = None,
    reponses_precedentes: list[str] | None = None,
    donnees_reelles: bool = True,
) -> dict[str, Any]:
    """Charge utile de l'agent « tuteur », minimisée.

    Elle ne contient ni matricule, ni nom, ni e-mail : le modèle n'a rien à
    faire de ces éléments. Elle porte l'unité, l'historique de la
    conversation et le dernier message du collaborateur.

    `donnees_reelles` vaut `True` par défaut : les mots du collaborateur
    sont des données personnelles, et la charge utile est présumée en
    contenir tant qu'elle ne déclare pas le contraire.
    """
    return {
        "kind": KIND,
        CLE_DEMANDE: str(demande.id),
        CLE_UNITE: str(unite.get("id") or ""),
        "format": str(getattr(demande.format, "value", demande.format)),
        "unite": {
            "id": str(unite.get("id") or ""),
            "titre": str(unite.get("titre") or ""),
            "objectif": str(unite.get("objectif") or ""),
            "notions": list(unite.get("notions") or []),
        },
        "historique": list(historique),
        "message": str(message or "").strip(),
        "exercice": exercice,
        "reponses_precedentes": [str(item) for item in (reponses_precedentes or [])],
        "donnees_reelles": donnees_reelles,
    }


def deposer_echange(
    session: Session,
    *,
    demande: Any,
    programme: dict[str, Any],
    unit_id: str,
    message: str,
    donnees_reelles: bool = True,
) -> Any:
    """Dépose le travail de réponse du tuteur dans la file.

    Le travail est idempotent : le même message, sur la même conversation,
    ne déclenche pas deux appels.

    L'historique transmis au modèle ne contient que les tours
    **antérieurs** au message en cours : le message du collaborateur est
    déjà porté par le champ `message`, et le voir deux fois dans la même
    charge utile confuse le modèle sur ce qui vient d'être dit.
    """
    from app.worker import deposer

    unite = tutor.contexte_unite(programme, unit_id)
    if not unite:
        raise ValueError(f"Unité inconnue dans le parcours : « {unit_id} ».")

    tours = tutor.historique_recents(session, demande.id, unit_id)
    # Le dernier tour est le message en cours : il a été écrit par le
    # service HTTP, juste avant ce dépôt. Il n'appartient pas à
    # l'historique.
    anterieurs = tours
    if tours and tours[-1].role == tutor.ROLE_COLLABORATEUR:
        anterieurs = tours[:-1]
    historique = [
        {"role": tour.role, "contenu": tour.contenu}
        for tour in anterieurs
        if tour.role == tutor.ROLE_COLLABORATEUR or tour.role == tutor.ROLE_TUTEUR
    ]
    charge = preparer_charge(
        demande=demande,
        unite=unite,
        historique=historique,
        message=message,
        exercice=unite.get("exercice"),
        reponses_precedentes=[
            tour.contenu for tour in anterieurs if tour.role == tutor.ROLE_COLLABORATEUR
        ][-5:],
        donnees_reelles=donnees_reelles,
    )
    return deposer(
        session,
        agent=AGENT,
        payload=charge,
        employee_id=str(demande.employee_id),
    )


def applicateur(
    session: Session,
    job: Any,
    contenu: dict[str, Any],
    run_id: uuid.UUID,
) -> None:
    """Conserve la réponse du tuteur dans la conversation.

    Le tour du collaborateur a déjà été conservé, par le service HTTP, au
    moment de la réception du message : l'applicateur n'ajoute que la
    **réponse**, qui n'existe qu'après l'appel au modèle.
    """
    payload = job.payload or {}
    request_id = str(payload.get(CLE_DEMANDE) or "")
    unit_id = str(payload.get(CLE_UNITE) or "")
    if not request_id or not unit_id:
        raise applicateurs.ApplicationRefusee(
            "Le travail ne porte pas de demande ni d'unité de formation.",
            code="DEMANDE_ABSENTE",
        )

    exercice = contenu.get("exercice_supplementaire")
    if not isinstance(exercice, dict):
        exercice = None
    elif exercice:
        exercice = {
            "prompt": str(exercice.get("prompt") or ""),
            "attendus": [str(item) for item in (exercice.get("attendus") or [])],
            "indices": [str(item) for item in (exercice.get("indices") or [])],
        }

    tutor.enregistrer_tour(
        session,
        request_id=uuid.UUID(request_id),
        employee_id=str(getattr(job, "employee_id", "") or ""),
        unit_id=unit_id,
        role=tutor.ROLE_TUTEUR,
        contenu=str(contenu.get("reponse") or ""),
        indices=[str(item) for item in (contenu.get("indices") or [])],
        exercice_supplementaire=exercice,
        comprehension=contenu.get("comprehension"),
        agent_run_id=run_id,
    )


def incident(session: Session, job: Any, code: str) -> None:
    """Répond à l'absence de production : la conversation est conservée.

    Le collaborateur voit ce qu'il a écrit ; l'absence de réponse est
    journalisée, et le parcours n'est jamais altéré par un échec du tuteur.
    """
    from app.services import audit

    audit.journaliser(
        session,
        actor="Agent tuteur",
        action="Conversation de tutorat",
        target=str(job.id),
        detail=(
            f"Aucune réponse produite (motif : {code}). "
            "Les tours déjà écrits sont conservés."
        ),
    )


#: L'applicateur et le gestionnaire d'incident sont enregistrés ici : le
#: worker ne connaît que le contrat, et le registre reste la source de
#: vérité.
applicateurs.enregistrer(AGENT, applicateur)
applicateurs.enregistrer_incident(AGENT, incident)


def statut(session: Session, request_id: uuid.UUID | str, unit_id: str) -> ResultatAgent:
    """État de l'agent tuteur pour une unité d'une demande."""
    travail = dernier_travail(
        session,
        agent=AGENT,
        kind=KIND,
        theme=str(request_id),
        cle_theme=CLE_DEMANDE,
    )
    return resultat_de(session, travail)


def etat(session: Session, request_id: uuid.UUID | str, unit_id: str) -> dict[str, Any]:
    """État complet de l'agent tuteur, pour l'interface."""
    resultat = statut(session, request_id, unit_id)
    return {
        "statut": resultat.statut.value,
        "message": statut_lisible(resultat),
        "code_erreur": resultat.code_erreur,
        "job_id": resultat.job_id,
        "termine_le": resultat.termine_le,
    }


def statut_lisible(resultat: ResultatAgent) -> str:
    """Statut de l'agent, en clair, pour l'interface."""
    if resultat.statut == StatutAgent.NON_DEMANDE:
        return "Aucun échange n'a été demandé au tuteur."
    if resultat.statut == StatutAgent.EN_ATTENTE:
        return "Le tuteur prépare sa réponse."
    if resultat.statut == StatutAgent.EN_COURS:
        return "Le tuteur répond."
    if resultat.statut == StatutAgent.PRET:
        return "Le tuteur a répondu."
    return "Le tuteur n'a pas pu répondre : les échanges écrits sont conservés."
