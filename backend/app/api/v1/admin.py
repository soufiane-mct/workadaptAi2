"""Espace administrateur : annuaire des comptes et validation des rôles.

Toutes les routes exigent le rôle `ADMIN` validé : la garde est appliquée côté
serveur, indépendamment de ce qu'affiche le frontend.
"""

import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import require_role
from app.core.db import get_db
from app.models import User
from app.models.enums import Role
from app.schemas.auth import PendingAccountsOut, RefuseRoleIn, UserOut
from app.services.accounts import (
    ApprovalNotAllowed,
    UnknownAccount,
    pending_accounts,
    refuse_role,
    user_payload,
    validate_role,
)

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


@router.get("/comptes/en-attente", response_model=PendingAccountsOut)
def comptes_en_attente(
    session: Session = Depends(get_db),
    current_user: User = Depends(_admin_only),
) -> PendingAccountsOut:
    """Comptes dont le rôle demande encore une décision.

    La file et son effectif sont établis par le serveur : le frontend ne
    recalcule rien.
    """
    del current_user
    en_attente = pending_accounts(session)
    return PendingAccountsOut(
        total=len(en_attente),
        accounts=[user_payload(utilisateur) for utilisateur in en_attente],
    )


@router.post("/comptes/{user_id}/valider-role", response_model=UserOut)
def valider_role(
    user_id: uuid.UUID,
    session: Session = Depends(get_db),
    current_user: User = Depends(_admin_only),
) -> UserOut:
    """Valide le rôle d'un compte : le serveur devient la référence."""
    try:
        utilisateur = validate_role(session, user_id, current_user)
    except UnknownAccount as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Compte introuvable.",
        ) from error
    except ApprovalNotAllowed as error:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(error),
        ) from error
    return user_payload(utilisateur)


@router.post("/comptes/{user_id}/refuser-role", response_model=UserOut)
def refuser_role(
    user_id: uuid.UUID,
    donnees: RefuseRoleIn,
    session: Session = Depends(get_db),
    current_user: User = Depends(_admin_only),
) -> UserOut:
    """Refuse le rôle demandé : le motif est conservé et sera présenté."""
    try:
        utilisateur = refuse_role(session, user_id, donnees.reason, current_user)
    except UnknownAccount as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Compte introuvable.",
        ) from error
    except ApprovalNotAllowed as error:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(error),
        ) from error
    return user_payload(utilisateur)
