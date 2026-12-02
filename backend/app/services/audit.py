"""Journal d'audit : toute décision sensible est traçable.

Le journal retient qui a décidé, sur quoi et pourquoi. Il est **nominatif par
nature** : sa lecture est réservée à l'administrateur, jamais aux vues RH
agrégées.
"""

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AuditEntry, User


def journaliser(
    session: Session,
    *,
    actor: str,
    action: str,
    target: str,
    detail: str,
    employee_id: str | None = None,
    ip: str | None = None,
) -> AuditEntry:
    """Ajoute une entrée au journal d'audit."""
    entree = AuditEntry(
        actor=actor,
        action=action,
        target=target,
        detail=detail,
        employee_id=employee_id,
        ip=ip,
        at=datetime.now(UTC),
    )
    session.add(entree)
    return entree


def journaliser_pour(
    session: Session,
    utilisateur: User,
    *,
    action: str,
    target: str,
    detail: str,
    employee_id: str | None = None,
) -> AuditEntry:
    """Ajoute une entrée en nommant le compte connecté comme acteur."""
    return journaliser(
        session,
        actor=utilisateur.email or utilisateur.full_name or str(utilisateur.id),
        action=action,
        target=target,
        detail=detail,
        employee_id=employee_id,
    )


def journal(
    session: Session,
    *,
    maximum: int = 200,
    action: str | None = None,
    cible: str | None = None,
    employee_id: str | None = None,
) -> list[AuditEntry]:
    """Journal d'audit, filtré et limité aux entrées les plus récentes."""
    requete = select(AuditEntry)
    if action:
        requete = requete.where(AuditEntry.action == action)
    if cible:
        requete = requete.where(AuditEntry.target == cible)
    if employee_id:
        requete = requete.where(AuditEntry.employee_id == employee_id)
    return list(session.scalars(requete.order_by(AuditEntry.at.desc()).limit(maximum)).all())


def cible_de(identifiant: uuid.UUID | str) -> str:
    """Cible textuelle d'une entrée d'audit."""
    return str(identifiant)


def detail_de(entree: AuditEntry) -> dict[str, Any]:
    """Vue publique d'une entrée d'audit."""
    return {
        "id": str(entree.id),
        "at": entree.at,
        "actor": entree.actor,
        "action": entree.action,
        "target": entree.target,
        "detail": entree.detail,
        "employee_id": entree.employee_id,
        "ip": entree.ip,
    }
