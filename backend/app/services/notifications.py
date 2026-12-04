"""Notifications applicatives, ciblées par rôle et par collaborateur.

Une notification est personnelle lorsqu'elle porte un `employee_id` : elle ne
quitte alors jamais le périmètre de son destinataire. Les notifications
d'encadrement et RH portent une audience de rôles : elles restent, elles,
agrégées.

Pour l'encadrement, l'audience de rôle est **nécessaire mais pas
suffisante** : un encadrant ne voit que les notifications **de son équipe**
(une notification globale, sans collaborateur, ou une notification adressée à
l'un de ses collaborateurs directs). Le cloisonnement est appliqué par le
serveur, jamais par l'interface.
"""

from collections.abc import Collection
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Notification
from app.models.enums import AppNotificationType, Role


def notifier(
    session: Session,
    *,
    employee_id: str | None,
    type: AppNotificationType,
    title: str,
    message: str,
    audience: list[str],
    link: str | None = None,
) -> Notification:
    """Crée une notification et la rattache à son destinataire ou à ses rôles."""
    notification = Notification(
        employee_id=employee_id,
        type=type,
        title=title,
        message=message,
        link=link,
        audience=list(audience),
        created_at=datetime.now(UTC),
    )
    session.add(notification)
    return notification


def visibles(
    session: Session,
    *,
    role: Role,
    employee_id: str | None,
    collaborateur_ids: Collection[str] | None = None,
    maximum: int = 100,
) -> list[Notification]:
    """Notifications visibles par un rôle donné.

    Un collaborateur ne voit que les notifications qui le concernent
    personnellement ; les rôles d'encadrement voient celles dont l'audience
    contient leur rôle, **restreintes à leur équipe** s'il s'agit d'un
    encadrant.
    """
    notifications = session.scalars(
        select(Notification).order_by(Notification.created_at.desc()).limit(maximum * 4)
    ).all()
    return [
        notification
        for notification in notifications
        if visible_par(
            notification,
            role=role,
            employee_id=employee_id,
            collaborateur_ids=collaborateur_ids,
        )
    ][:maximum]


def visible_par(
    notification: Notification,
    *,
    role: Role,
    employee_id: str | None,
    collaborateur_ids: Collection[str] | None = None,
) -> bool:
    """Une notification personnelle ne quitte jamais son collaborateur."""
    if role == Role.EMPLOYEE:
        return bool(employee_id) and notification.employee_id == employee_id
    if role.value not in (notification.audience or []):
        return False
    if role == Role.MANAGER:
        # Un encadrant ne voit que les notifications **de son équipe** : une
        # notification globale (sans collaborateur), ou une notification
        # adressée à l'un de ses collaborateurs directs. La notification d'un
        # collaborateur d'un autre encadrant lui reste invisible.
        if notification.employee_id is None:
            return True
        return notification.employee_id in (collaborateur_ids or ())
    return True


def marquer_lue(
    session: Session,
    notification_id: str,
    *,
    role: Role,
    employee_id: str | None,
    collaborateur_ids: Collection[str] | None = None,
) -> bool:
    """Marque une notification comme lue, si elle est visible par le rôle."""
    notification = session.get(Notification, notification_id)
    if notification is None:
        return False
    if not visible_par(
        notification,
        role=role,
        employee_id=employee_id,
        collaborateur_ids=collaborateur_ids,
    ):
        return False
    notification.read_at = datetime.now(UTC)
    return True


def marquer_toutes_lues(
    session: Session,
    *,
    role: Role,
    employee_id: str | None,
    collaborateur_ids: Collection[str] | None = None,
) -> int:
    """Marque comme lues toutes les notifications visibles par le rôle."""
    cible = visibles(
        session,
        role=role,
        employee_id=employee_id,
        collaborateur_ids=collaborateur_ids,
    )
    maintenant = datetime.now(UTC)
    for notification in cible:
        if notification.read_at is None:
            notification.read_at = maintenant
    return len(cible)


def non_lues(
    session: Session,
    *,
    role: Role,
    employee_id: str | None,
    collaborateur_ids: Collection[str] | None = None,
) -> int:
    """Nombre de notifications non lues pour un rôle."""
    return sum(
        1
        for notification in visibles(
            session,
            role=role,
            employee_id=employee_id,
            collaborateur_ids=collaborateur_ids,
        )
        if notification.read_at is None
    )


def vue_publique(notification: Notification) -> dict[str, Any]:
    """Vue publique d'une notification."""
    return {
        "id": str(notification.id),
        "employee_id": notification.employee_id,
        "type": notification.type.value,
        "title": notification.title,
        "message": notification.message,
        "link": notification.link,
        "audience": list(notification.audience or []),
        "read_at": notification.read_at,
        "created_at": notification.created_at,
    }
