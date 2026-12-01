"""Dépendances FastAPI : session, compte courant et gardes par rôle."""

import uuid
from collections.abc import Callable

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import TokenError, decode_access_token, hash_token
from app.models import Device, User
from app.models.enums import Role

bearer_scheme = HTTPBearer(auto_error=False)

CREDENTIALS_ERROR = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED,
    detail="Authentification requise.",
    headers={"WWW-Authenticate": "Bearer"},
)


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    session: Session = Depends(get_db),
) -> User:
    """Renvoie le compte du jeton d'accès, ou refuse la requête."""
    if credentials is None or not credentials.credentials:
        raise CREDENTIALS_ERROR
    try:
        payload = decode_access_token(credentials.credentials)
    except TokenError as error:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(error),
            headers={"WWW-Authenticate": "Bearer"},
        ) from error

    try:
        user_id = uuid.UUID(str(payload.get("sub")))
    except (TypeError, ValueError) as error:
        raise CREDENTIALS_ERROR from error

    user = session.get(User, user_id)
    if user is None or not user.is_active:
        raise CREDENTIALS_ERROR
    return user


def require_role(*roles: Role) -> Callable[..., User]:
    """Garde : n'autorise que les rôles indiqués."""

    def dependency(current_user: User = Depends(get_current_user)) -> User:
        if current_user.role not in roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Accès refusé pour votre rôle.",
            )
        return current_user

    return dependency


def get_employee(current_user: User = Depends(get_current_user)) -> User:
    """Compte collaborateur : les ressources personnelles lui sont réservées."""
    if current_user.role != Role.EMPLOYEE or not current_user.employee_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cet espace est réservé aux collaborateurs.",
        )
    return current_user


def employee_id_de(current_user: User = Depends(get_employee)) -> str:
    """Identifiant métier du collaborateur connecté.

    Il vient du jeton : aucun paramètre d'URL ne peut désigner un autre
    collaborateur.
    """
    identifiant = current_user.employee_id
    if not identifiant:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cet espace est réservé aux collaborateurs.",
        )
    return identifiant


def get_sync_device(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    session: Session = Depends(get_db),
) -> Device:
    """Appareil émetteur identifié par son jeton de synchronisation."""
    if credentials is None or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Jeton de synchronisation requis.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    device = session.scalar(
        select(Device).where(Device.sync_token_hash == hash_token(credentials.credentials))
    )
    if device is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Jeton de synchronisation inconnu.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return device
