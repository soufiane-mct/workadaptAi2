"""Authentification : inscription, connexion, session."""

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.db import get_db
from app.core.tenant import contexte_installation
from app.models import User
from app.schemas.auth import (
    LoginInput,
    LogoutInput,
    RefreshInput,
    RegisterInput,
    TokenPair,
    UserOut,
)
from app.services.accounts import (
    AccountAlreadyExists,
    AccountRejected,
    InvalidCredentials,
    InvalidRefreshToken,
    WeakPassword,
    authenticate_user,
    issue_token_pair,
    register_account,
    revoke_refresh_token,
    rotate_token_pair,
    user_payload,
)

router = APIRouter(prefix="/auth", tags=["authentification"])


@router.post("/register", response_model=TokenPair, status_code=status.HTTP_201_CREATED)
def register(data: RegisterInput, session: Session = Depends(get_db)) -> TokenPair:
    """Crée un compte et ouvre une session.

    La session est ouverte, mais le rôle demandé reste **en attente** : aucun
    espace métier n'est accessible tant qu'un administrateur ne l'a pas
    validé.

    Le compte rejoint l'**organisation de l'installation** : c'est le
    serveur qui décide, jamais le client.
    """
    try:
        with contexte_installation(session):
            user = register_account(session, data)
    except AccountAlreadyExists as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Un compte utilise déjà cette adresse e-mail.",
        ) from error
    except WeakPassword as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(error),
        ) from error
    return issue_token_pair(session, user)


@router.post("/login", response_model=TokenPair)
def login(data: LoginInput, session: Session = Depends(get_db)) -> TokenPair:
    """Ouvre une session à partir d'une adresse e-mail et d'un mot de passe."""
    try:
        user = authenticate_user(session, data.email, data.password)
    except AccountRejected as error:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=error.reason,
        ) from error
    except InvalidCredentials as error:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Adresse e-mail ou mot de passe incorrect.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from error
    return issue_token_pair(session, user)


@router.post("/refresh", response_model=TokenPair)
def refresh(data: RefreshInput, session: Session = Depends(get_db)) -> TokenPair:
    """Renvoie un nouveau couple de jetons et révoque le précédent."""
    try:
        return rotate_token_pair(session, data.refresh_token)
    except InvalidRefreshToken as error:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session expirée ou révoquée.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from error


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    data: LogoutInput,
    session: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Response:
    """Révoque le jeton de rafraîchissement du compte connecté."""
    try:
        revoke_refresh_token(session, data.refresh_token, current_user.id)
    except InvalidRefreshToken as error:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session inconnue.",
        ) from error
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/me", response_model=UserOut)
def me(current_user: User = Depends(get_current_user)) -> UserOut:
    """Compte associé au jeton d'accès présenté.

    Lisible même par un compte en attente : c'est ce qui permet à la personne
    de connaître le rôle demandé et l'état de sa demande.
    """
    return user_payload(current_user)
