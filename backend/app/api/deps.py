"""Dépendances FastAPI : session, compte courant et gardes par rôle."""

import uuid
from collections.abc import Callable

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import TokenError, decode_access_token, hash_token, organization_from_token
from app.core.session_cookies import lire_cookie_acces
from app.core.tenant import (
    contexte_organization,
    resolution_identite,
)
from app.models import Device, User
from app.models.enums import Role

bearer_scheme = HTTPBearer(auto_error=False)

CREDENTIALS_ERROR = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED,
    detail="Authentification requise.",
    headers={"WWW-Authenticate": "Bearer"},
)


def _jeton_present(
    request: Request, credentials: HTTPAuthorizationCredentials | None
) -> str | None:
    """Jeton d'accès présenté par la requête.

    Deux voies sont acceptées : l'en-tête `Authorization` (mode `bearer`,
    développement, ligne de commande, collecteur) et le cookie `httpOnly`
    (mode `cookie`, déploiement). Elles portent le même jeton : la session
    n'est pas moins sûre dans un cas que dans l'autre.
    """
    if credentials is not None and credentials.credentials:
        return credentials.credentials.strip()
    return lire_cookie_acces(request)


def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    session: Session = Depends(get_db),
) -> User:
    """Renvoie le compte du jeton d'accès, ou refuse la requête."""
    jeton = _jeton_present(request, credentials)
    if not jeton:
        raise CREDENTIALS_ERROR
    try:
        payload = decode_access_token(jeton)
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

    organisation = organization_from_token(payload)
    if organisation is None:
        raise CREDENTIALS_ERROR

    # Le compte est relu **dans** son organisation : un jeton qui
    # _pointerait ailleurs ne trouverait rien. Le contexte de la requête
    # est normalement déjà posé par le middleware ; ce bloc garantit
    # qu'une lecture directe de cette dépendance reste cloisonnée.
    with contexte_organization(organisation):
        user = session.get(User, user_id)
        if user is None or not user.is_active:
            raise CREDENTIALS_ERROR
        if user.organization_id != organisation:
            raise CREDENTIALS_ERROR
        # Le catalogue des outils est **versionné** : une approbation peut
        # le modifier en cours de service. Il est donc relu au passage —
        # au plus une fois toutes les trente secondes — pour que l'analyse,
        # la collecte et la lecture de CV suivent la version en vigueur.
        _rafraichir_catalogue(session)
        return user


def _rafraichir_catalogue(session: Session) -> None:
    """Relit le catalogue en base, sans jamais faire échouer une requête.

    Une version illisible ne remplace pas le catalogue en service : elle
    est signalée dans l'état du catalogue, et la version précédente
    continue de faire foi.
    """
    from app.services import catalogue

    try:
        catalogue.rafraichir(session)
    except Exception:  # pragma: no cover - jamais une requête cassée
        return


def require_validated_account(current_user: User = Depends(get_current_user)) -> User:
    """Garde : n'autorise que les comptes dont le rôle a été validé.

    Un compte inscrit attend une décision administrative : il peut lire son
    propre profil, mais pas les espaces métier. Le serveur est l'autorité :
    c'est lui qui refuse l'accès, pas l'écran qui le fait.
    """
    if current_user.role_validated_at is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Votre compte attend la validation d'un administrateur.",
        )
    return current_user


def require_role(*roles: Role) -> Callable[..., User]:
    """Garde : n'autorise que les rôles indiqués, une fois le rôle validé."""

    def dependency(current_user: User = Depends(require_validated_account)) -> User:
        if current_user.role not in roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Accès refusé pour votre rôle.",
            )
        return current_user

    return dependency


def get_employee(current_user: User = Depends(require_validated_account)) -> User:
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
    """Appareil émetteur identifié par son jeton de synchronisation.

    Le jeton de synchronisation n'est pas un jeton d'accès : il ne porte
    pas l'organisation. L'appareil est donc retrouvé **hors
    cloisonnement**, sur l'empreinte du jeton — une valeur unique dans
    toute l'installation — et c'est l'appareil qui porte l'organisation.
    """
    if credentials is None or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Jeton de synchronisation requis.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    with resolution_identite():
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
