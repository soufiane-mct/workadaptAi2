"""Authentification : inscription, connexion, session."""

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, limitation_debit_authentification
from app.core.db import get_db
from app.core.session_cookies import (
    cookies_actifs,
    effacer_cookies,
    lire_cookie_refresh,
    poser_cookies,
)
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


def _session_en_cookie(response: Response, paire: TokenPair) -> TokenPair:
    """Porte la session dans des cookies `httpOnly` et **vide** le corps.

    En mode `cookie`, les jetons ne quittent jamais le serveur par la
    réponse : ils sont posés dans des cookies que le JavaScript de la page ne
    peut pas lire. Le corps ne contient donc plus de jeton, et le champ
    `mode` indique au client que la session est déjà ouverte.
    """
    poser_cookies(response, paire.access_token, paire.refresh_token)
    return TokenPair(
        access_token="",
        refresh_token="",
        token_type=paire.token_type,
        expires_in=paire.expires_in,
        mode="cookie",
    )


@router.post("/register", response_model=TokenPair, status_code=status.HTTP_201_CREATED)
def register(
    data: RegisterInput,
    response: Response,
    session: Session = Depends(get_db),
) -> TokenPair:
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
    paire = issue_token_pair(session, user)
    if cookies_actifs():
        return _session_en_cookie(response, paire)
    return paire


@router.post(
    "/login",
    response_model=TokenPair,
    dependencies=[Depends(limitation_debit_authentification)],
)
def login(
    data: LoginInput,
    response: Response,
    session: Session = Depends(get_db),
) -> TokenPair:
    """Ouvre une session à partir d'une adresse e-mail et d'un mot de passe.

    La connexion est le seul moment où le serveur vérifie un **secret** :
    c'est donc le seul moment où le plafond strict s'applique. Le reste de
    la route (inscription, renouvellement, déconnexion) reste borné par le
    plafond général.
    """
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
    paire = issue_token_pair(session, user)
    if cookies_actifs():
        return _session_en_cookie(response, paire)
    return paire


@router.post("/refresh", response_model=TokenPair)
def refresh(
    request: Request,
    response: Response,
    data: RefreshInput,
    session: Session = Depends(get_db),
) -> TokenPair:
    """Renvoie un nouveau couple de jetons et révoque le précédent.

    En mode `cookie`, le jeton de rafraîchissement est lu dans le cookie
    `httpOnly` : le corps de la requête peut être vide.
    """
    jeton = data.refresh_token
    if cookies_actifs() and not jeton:
        jeton = lire_cookie_refresh(request) or ""
    if not jeton:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session expirée ou révoquée.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        paire = rotate_token_pair(session, jeton)
    except InvalidRefreshToken as error:
        if cookies_actifs():
            effacer_cookies(response)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session expirée ou révoquée.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from error
    if cookies_actifs():
        return _session_en_cookie(response, paire)
    return paire


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    request: Request,
    response: Response,
    data: LogoutInput,
    session: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Response:
    """Révoque le jeton de rafraîchissement du compte connecté.

    En mode `cookie`, c'est le cookie qui porte la session à révoquer, et
    les cookies sont effacés : la session est fermée **des deux côtés**.
    """
    jeton = data.refresh_token
    if cookies_actifs() and not jeton:
        jeton = lire_cookie_refresh(request) or ""
    try:
        if jeton:
            revoke_refresh_token(session, jeton, current_user.id)
    except InvalidRefreshToken as error:
        if cookies_actifs():
            effacer_cookies(response)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session inconnue.",
        ) from error
    if cookies_actifs():
        effacer_cookies(response)
    # La réponse **injectée** est retournée : FastAPI n'en conserve pas les
    # en-têtes sors si la route renvoie une autre réponse. C'est donc elle
    # qui porte l'effacement des cookies.
    response.status_code = status.HTTP_204_NO_CONTENT
    return response


@router.get("/me", response_model=UserOut)
def me(current_user: User = Depends(get_current_user)) -> UserOut:
    """Compte associé au jeton d'accès présenté.

    Lisible même par un compte en attente : c'est ce qui permet à la personne
    de connaître le rôle demandé et l'état de sa demande.
    """
    return user_payload(current_user)
