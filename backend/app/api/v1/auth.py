"""Authentification : inscription, connexion, session."""

from datetime import UTC, datetime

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
from app.core.tenant import contexte_installation, contexte_organization
from app.models import User
from app.schemas.auth import (
    LoginInput,
    LoginOut,
    LogoutInput,
    MfaActivationIn,
    MfaCodeIn,
    MfaEnrollementOut,
    MfaEtatOut,
    MfaVerificationIn,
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
    creer_defi_mfa,
    issue_token_pair,
    lire_defi_mfa,
    register_account,
    revoke_refresh_token,
    rotate_token_pair,
    user_payload,
)
from app.services.audit import journaliser_pour
from app.services.mfa import (
    CodeInvalide,
    chiffrer,
    code_deja_utilise,
    dechiffrer,
    empreinte_code,
    generer_secret,
    role_exige,
    uri_de_configuration,
    verifier_code,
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
    response_model=LoginOut,
    dependencies=[Depends(limitation_debit_authentification)],
)
def login(
    data: LoginInput,
    response: Response,
    session: Session = Depends(get_db),
) -> LoginOut:
    """Ouvre une session à partir d'une adresse e-mail et d'un mot de passe.

    Quand le compte porte un second facteur, **aucun jeton** n'est
    renvoyé : la réponse ne contient qu'un défi, à vérifier par un code.
    La session n'existe pas encore à ce moment-là.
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

    if user.mfa_enabled:
        # Le mot de passe est correct, mais la session n'est pas encore
        # ouverte : un code est encore exigé.
        return LoginOut(mfa_required=True, challenge=creer_defi_mfa(user))

    paire = issue_token_pair(session, user)
    if cookies_actifs():
        paire = _session_en_cookie(response, paire)
    return LoginOut(
        mfa_required=False,
        access_token=paire.access_token,
        refresh_token=paire.refresh_token,
        token_type=paire.token_type,
        expires_in=paire.expires_in,
        mode=paire.mode,
    )


@router.post(
    "/mfa/verify",
    response_model=LoginOut,
    dependencies=[Depends(limitation_debit_authentification)],
)
def verifier_second_facteur(
    request: Request,
    response: Response,
    data: MfaVerificationIn,
    session: Session = Depends(get_db),
) -> LoginOut:
    """Vérifie le code de second facteur et ouvre enfin la session.

    Le code est présenté avec le défi reçu à la connexion. Un code déjà
    utilisé est refusé : le rejeu n'est pas possible.

    À ce moment-là, **aucune session n'existe** : le défi n'est pas un
    jeton d'accès, et le middleware ne peut donc pas poser le périmètre
    de l'entreprise. C'est le défi lui-même — signé par le serveur — qui
    porte l'organisation, et c'est lui qui la réinstalle avant la lecture
    du compte et avant l'écriture du journal d'audit.
    """
    try:
        defi = lire_defi_mfa(data.challenge)
    except InvalidRefreshToken as error:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(error),
        ) from error

    with contexte_organization(defi.organization_id):
        user = session.get(User, defi.user_id)
        if user is None or not user.mfa_enabled or not user.mfa_secret:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="La demande de vérification n'est plus valide.",
            )

        try:
            secret = dechiffrer(user.mfa_secret)
            verifier_code(
                secret,
                data.code,
                deja_utilise=code_deja_utilise(user.mfa_last_code_hash, data.code),
            )
        except CodeInvalide as error:
            journaliser_pour(
                session,
                user,
                action="Double authentification",
                target=str(user.id),
                detail="Code de second facteur refusé.",
                employee_id=user.employee_id,
            )
            session.commit()
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=str(error),
            ) from error

        user.mfa_last_verified_at = datetime.now(UTC)
        user.mfa_last_code_hash = empreinte_code(data.code)
        session.commit()

        paire = issue_token_pair(session, user)

    if cookies_actifs():
        paire = _session_en_cookie(response, paire)
    return LoginOut(
        mfa_required=False,
        access_token=paire.access_token,
        refresh_token=paire.refresh_token,
        token_type=paire.token_type,
        expires_in=paire.expires_in,
        mode=paire.mode,
    )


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


# --------------------------------------------------------------------------
# Double authentification : enrôlement, activation, désactivation
# --------------------------------------------------------------------------


@router.get("/mfa", response_model=MfaEtatOut)
def etat_second_facteur(
    current_user: User = Depends(get_current_user),
) -> MfaEtatOut:
    """État du second facteur du compte connecté."""
    return MfaEtatOut(
        active=bool(current_user.mfa_enabled),
        exigee=role_exige(current_user.role),
        derniere_verification=current_user.mfa_last_verified_at,
    )


@router.post("/mfa/enroll", response_model=MfaEnrollementOut)
def enroller_second_facteur(
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> MfaEnrollementOut:
    """Prépare l'enrôlement du second facteur.

    Un secret est généré et **chiffré** avant d'être conservé. Il est
    renvoyé ici, une seule fois : à la personne de le flasher dans son
    application d'authentification.

    L'enrôlement n'est **pas** actif tant qu'un code correct n'a pas été
    présenté : un secret généré mais jamais confirmé ne protège rien, et
    pourrait bloquer l'accès au compte.
    """
    secret = generer_secret()
    current_user.mfa_secret = chiffrer(secret)
    current_user.mfa_enabled = False
    current_user.mfa_enrolled_at = None
    current_user.mfa_last_code_hash = None
    session.commit()

    journaliser_pour(
        session,
        current_user,
        action="Double authentification",
        target=str(current_user.id),
        detail="Enrôlement du second facteur commencé.",
        employee_id=current_user.employee_id,
    )
    session.commit()

    return MfaEnrollementOut(
        secret=secret,
        uri=uri_de_configuration(secret, current_user.email or str(current_user.id)),
        active=False,
    )


@router.post("/mfa/activate", response_model=MfaEtatOut)
def activer_second_facteur(
    data: MfaActivationIn,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> MfaEtatOut:
    """Active le second facteur, après présentation d'un code correct.

    Le secret présenté doit être celui que le serveur a chiffré : c'est
    la preuve que la personne a bien flasché le bon secret.
    """
    if not current_user.mfa_secret:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Aucun enrôlement en cours. Commencez par l'enrôlement.",
        )
    try:
        secret_attendu = dechiffrer(current_user.mfa_secret)
        secret_presented = data.secret.strip().upper().replace(" ", "")
        if secret_presented != secret_attendu:
            raise CodeInvalide("Le secret présenté ne correspond pas à l'enrôlement.")
        verifier_code(secret_attendu, data.code)
    except CodeInvalide as error:
        journaliser_pour(
            session,
            current_user,
            action="Double authentification",
            target=str(current_user.id),
            detail="Activation du second facteur refusée.",
            employee_id=current_user.employee_id,
        )
        session.commit()
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(error),
        ) from error

    current_user.mfa_enabled = True
    current_user.mfa_enrolled_at = datetime.now(UTC)
    current_user.mfa_last_verified_at = datetime.now(UTC)
    # Le code d'activation n'est **pas** marqué comme utilisé : c'est une
    # confirmation d'enrôlement, faite depuis une session déjà ouverte, et
    # non une authentification. Le marquer empêcherait la personne de se
    # connecter juste après avec le même code, qui est encore valide.
    current_user.mfa_last_code_hash = None
    session.commit()

    journaliser_pour(
        session,
        current_user,
        action="Double authentification",
        target=str(current_user.id),
        detail="Second facteur activé.",
        employee_id=current_user.employee_id,
    )
    session.commit()

    return MfaEtatOut(
        active=True,
        exigee=role_exige(current_user.role),
        derniere_verification=current_user.mfa_last_verified_at,
    )


@router.post("/mfa/disable", response_model=MfaEtatOut)
def desactiver_second_facteur(
    data: MfaCodeIn,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> MfaEtatOut:
    """Désactive le second facteur, après présentation d'un code correct.

    Le code est exigé même pour désactiver : sans lui, un compte volé
    pourrait supprimer sa propre protection.
    """
    if not current_user.mfa_enabled or not current_user.mfa_secret:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Aucun second facteur n'est actif sur ce compte.",
        )
    try:
        secret = dechiffrer(current_user.mfa_secret)
        verifier_code(secret, data.code)
    except CodeInvalide as error:
        journaliser_pour(
            session,
            current_user,
            action="Double authentification",
            target=str(current_user.id),
            detail="Désactivation du second facteur refusée.",
            employee_id=current_user.employee_id,
        )
        session.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(error),
        ) from error

    current_user.mfa_enabled = False
    current_user.mfa_secret = None
    current_user.mfa_enrolled_at = None
    current_user.mfa_last_code_hash = None
    session.commit()

    journaliser_pour(
        session,
        current_user,
        action="Double authentification",
        target=str(current_user.id),
        detail="Second facteur désactivé.",
        employee_id=current_user.employee_id,
    )
    session.commit()

    return MfaEtatOut(
        active=False,
        exigee=role_exige(current_user.role),
        derniere_verification=current_user.mfa_last_verified_at,
    )
