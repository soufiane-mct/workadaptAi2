"""Espace administrateur : annuaire des comptes et validation des rôles.

Toutes les routes exigent le rôle `ADMIN` : la garde est appliquée côté serveur,
indépendamment de ce qu'affiche le frontend.
"""

import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import require_role
from app.core.db import get_db
from app.models import User
from app.models.enums import Role
from app.schemas.auth import UserOut
from app.services.accounts import UnknownAccount, user_payload, validate_role

router = APIRouter(prefix="/admin", tags=["administration"])

_admin_only = require_role(Role.ADMIN)


@router.get("/comptes", response_model=list[UserOut])
def comptes(
    session: Session = Depends(get_db),
    current_user: User = Depends(_admin_only),
) -> list[UserOut]:
    """Annuaire des comptes : réservé à l'administrateur."""
    utilisateurs = session.scalars(select(User).order_by(User.created_at)).all()
    del current_user
    return [user_payload(utilisateur) for utilisateur in utilisateurs]


@router.post("/comptes/{user_id}/valider-role", response_model=UserOut)
def valider_role(
    user_id: uuid.UUID,
    session: Session = Depends(get_db),
    current_user: User = Depends(_admin_only),
) -> UserOut:
    """Valide le rôle d'un compte : le serveur devient la référence."""
    try:
        utilisateur = validate_role(session, user_id, current_user.email)
    except UnknownAccount as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Compte introuvable.",
        ) from error
    return user_payload(utilisateur)
