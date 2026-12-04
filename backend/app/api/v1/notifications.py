"""Notifications : chaque étape de la boucle reste lisible.

Un collaborateur ne voit que ses propres notifications. Les ressources
humaines voient les notifications dont l'audience contient leur rôle. Un
encadrant ne voit que les notifications **de son équipe** : la règle est
appliquée par le serveur, pas dans le navigateur.
"""

import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import require_validated_account
from app.core.db import get_db
from app.models import Notification, User
from app.models.enums import Role
from app.schemas.pilotage import NotificationOut, NotificationSummary
from app.services import equipe as equipe_service
from app.services import notifications

router = APIRouter(prefix="/notifications", tags=["notifications"])


def _equipe(session: Session, current_user: User) -> list[str] | None:
    """Collaborateurs visibles par l'encadrant connecté.

    `None` signifie « pas de restriction d'équipe » : c'est le cas des rôles
    qui n'ont pas d'équipe (ressources humaines, administrateur).
    """
    if current_user.role == Role.MANAGER:
        return equipe_service.collaborateurs_de(session, current_user)
    return None


@router.get("", response_model=list[NotificationOut])
def lister(
    maximum: int = 100,
    current_user: User = Depends(require_validated_account),
    session: Session = Depends(get_db),
) -> list[NotificationOut]:
    """Notifications visibles par le rôle connecté."""
    items = notifications.visibles(
        session,
        role=current_user.role,
        employee_id=current_user.employee_id,
        collaborateur_ids=_equipe(session, current_user),
        maximum=max(1, min(maximum, 500)),
    )
    return [NotificationOut(**notifications.vue_publique(item)) for item in items]


@router.get("/non-lues", response_model=NotificationSummary)
def non_lues(
    current_user: User = Depends(require_validated_account),
    session: Session = Depends(get_db),
) -> NotificationSummary:
    """Nombre de notifications non lues pour le rôle connecté."""
    items = notifications.visibles(
        session,
        role=current_user.role,
        employee_id=current_user.employee_id,
        collaborateur_ids=_equipe(session, current_user),
    )
    return NotificationSummary(
        unread=sum(1 for item in items if item.read_at is None),
        total=len(items),
    )


@router.post("/{notification_id}/lue", response_model=NotificationOut)
def marquer_lue(
    notification_id: uuid.UUID,
    current_user: User = Depends(require_validated_account),
    session: Session = Depends(get_db),
) -> NotificationOut:
    """Marque une notification comme lue."""
    if not notifications.marquer_lue(
        session,
        str(notification_id),
        role=current_user.role,
        employee_id=current_user.employee_id,
        collaborateur_ids=_equipe(session, current_user),
    ):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Notification introuvable.",
        )
    session.commit()
    session.expire_all()
    item = session.get(Notification, notification_id)
    if item is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Notification introuvable.",
        )
    return NotificationOut(**notifications.vue_publique(item))


@router.post("/tout-lire", response_model=NotificationSummary)
def tout_lire(
    current_user: User = Depends(require_validated_account),
    session: Session = Depends(get_db),
) -> NotificationSummary:
    """Marque comme lues toutes les notifications visibles par le rôle."""
    notifications.marquer_toutes_lues(
        session,
        role=current_user.role,
        employee_id=current_user.employee_id,
        collaborateur_ids=_equipe(session, current_user),
    )
    session.commit()
    items = notifications.visibles(
        session,
        role=current_user.role,
        employee_id=current_user.employee_id,
        collaborateur_ids=_equipe(session, current_user),
    )
    return NotificationSummary(
        unread=sum(1 for item in items if item.read_at is None),
        total=len(items),
    )
