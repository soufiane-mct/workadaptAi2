"""Équipe directe d'un encadrant.

Un collaborateur a **au plus un** encadrant direct : la colonne
`users.manager_id` est une auto-référence unique. L'affectation n'est jamais
déduite — c'est une décision administrative, prise par un administrateur.

Le serveur est l'autorité du périmètre : toutes les surfaces d'encadrement
filtrent sur l'**équipe réellement affectée**, jamais sur le rôle seul. Un
collaborateur sans encadrant n'est visible d'aucun encadrant ; un encadrant
ne voit que ses collaborateurs directs, jamais ceux d'un autre encadrant.

Le rôle canonique reste `MANAGER` : il n'existe aucun rôle `SUPERVISOR`.
"""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import User
from app.models.enums import Role
from app.services import audit


class UnknownAccount(Exception):
    """Le compte visé n'existe pas."""


class InvalidAssignment(Exception):
    """L'affectation demandée n'est pas permitted.

    Le message est en français : il est présenté à l'administrateur.
    """


def collaborateurs_de(session: Session, encadrant: User) -> list[str]:
    """Identifiants métier des collaborateurs **directs** de l'encadrant.

    La liste est vide si l'encadrant n'a personne : l'interface affiche alors
    une équipe vide, jamais l'organisation entière.
    """
    identifiants = session.scalars(
        select(User.employee_id).where(
            User.manager_id == encadrant.id,
            User.role == Role.EMPLOYEE,
            User.employee_id.is_not(None),
            User.is_active.is_(True),
        )
    ).all()
    return [identifiant for identifiant in identifiants if identifiant]


def est_collaborateur(session: Session, encadrant_id: uuid.UUID, employee_id: str | None) -> bool:
    """Vrai si le collaborateur est rattaché directement à cet encadrant."""
    if not employee_id:
        return False
    trouve = session.scalar(
        select(User.id).where(
            User.employee_id == employee_id,
            User.manager_id == encadrant_id,
            User.role == Role.EMPLOYEE,
        )
    )
    return trouve is not None


def affecter_encadrant(
    session: Session,
    *,
    collaborateur: User,
    encadrant: User | None,
    auteur: User | None = None,
) -> User:
    """Affecte (ou retire) l'encadrant direct d'un collaborateur.

    `encadrant=None` retire l'affectation : le collaborateur redevient
    invisible de tout espace d'encadrement.

    L'affectation est journalisée : elle est une décision sensible.
    """
    if collaborateur.role != Role.EMPLOYEE or not collaborateur.employee_id:
        raise InvalidAssignment("Seul un compte collaborateur peut recevoir un encadrant direct.")
    if encadrant is not None:
        if encadrant.role != Role.MANAGER:
            raise InvalidAssignment("L'encadrant direct doit porter le rôle MANAGER.")
        if encadrant.role_validated_at is None:
            raise InvalidAssignment("Le rôle de l'encadrant doit être validé.")
        if not encadrant.is_active:
            raise InvalidAssignment("Le compte de l'encadrant est désactivé.")
        if encadrant.id == collaborateur.id:
            raise InvalidAssignment("Un compte ne peut pas être son propre encadrant.")

    collaborateur.manager_id = encadrant.id if encadrant is not None else None
    session.flush()

    if auteur is not None:
        audit.journaliser_pour(
            session,
            auteur,
            action="Affectation d'un encadrant",
            target=str(collaborateur.id),
            detail=(
                f"Encadrant direct : {encadrant.full_name if encadrant is not None else 'aucun'}"
            ),
            employee_id=collaborateur.employee_id,
        )
    return collaborateur
