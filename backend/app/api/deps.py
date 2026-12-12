"""Dépendances FastAPI : session, compte courant et gardes par rôle."""

import uuid
from collections.abc import Callable

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.db import get_db
from app.core.security import TokenError, decode_access_token, hash_token, organization_from_token
from app.core.session_cookies import lire_cookie_acces
from app.core.tenant import (
    contexte_organization,
    resolution_identite,
)
from app.models import Device, User
from app.models.enums import Role
from app.services import rate_limit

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


def _adresse_client(request: Request) -> str:
    """Adresse réseau de l'appelant.

    C'est l'adresse vue par le serveur. Derrière un reverse proxy, elle
    n'est l'adresse réelle du client que si le proxy est **déclaré
    fiable** : Uvicorn ne prend alors en compte les en-têtes
    `X-Forwarded-For` que pour les proxies listés dans
    `FORWARDED_ALLOW_IPS`. C'est le réglage documenté dans le guide
    d'exploitation.
    """
    client = request.client
    if client is not None and client.host:
        return client.host
    return "adresse-inconnue"


def _identifiant_du_jeton(request: Request) -> str | None:
    """Identifiant du compte porté par le jeton présenté, s'il y en a un.

    Le jeton est décodé, pas vérifié ici : un jeton falsifié donne un
    identifiant qui ne correspond à aucun compte, et le contrôle d'accès
    de la route le refusera de toute façon. Le but est seulement de
    compter les requêtes par personne, même sur une requête refusée.
    """
    jeton = lire_cookie_acces(request)
    if not jeton:
        entete = request.headers.get("authorization")
        if not entete:
            return None
        morceaux = entete.split(None, 1)
        if len(morceaux) != 2 or morceaux[0].lower() != "bearer":
            return None
        jeton = morceaux[1].strip()
    if not jeton:
        return None
    try:
        payload = decode_access_token(jeton)
    except TokenError:
        return None
    sujet = payload.get("sub")
    return str(sujet) if sujet else None


def _refus_debit(decision: rate_limit.Decision) -> HTTPException:
    """Réponse 429, avec le délai avant réouverture de la fenêtre."""
    return HTTPException(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        detail=(f"Trop de requêtes. Réessayez dans {decision.retry_after_s} seconde(s)."),
        headers={
            "Retry-After": str(decision.retry_after_s),
            "X-RateLimit-Scope": decision.scope,
        },
    )


def limitation_debit(
    request: Request,
    session: Session = Depends(get_db),
) -> None:
    """Plafonne le débit de l'API, par adresse IP et par utilisateur.

    Le plafond **par adresse IP** s'applique à toutes les requêtes, et
    donc aussi aux tentatives de connexion : c'est le seul moyen de
    borner une attaque par essai de mot de passe, puisqu'aucun compte
    n'existe encore à ce moment-là.

    Les plafonds **par utilisateur** ne s'appliquent qu'à une session
    établie : ils borment la part de service qu'une personne peut
    consommer, sans punir une entreprise dont plusieurs personnes
    travaillent en même temps depuis la même adresse.
    """
    adresse = rate_limit.pseudonyme_adresse(_adresse_client(request))
    decision = rate_limit.autorise(
        session,
        scope="ip",
        cle=adresse,
        plafond=settings.rate_limit_ip_per_minute,
        fenetre_s=rate_limit.FENETRE_MINUTE,
    )
    if not decision.autorise:
        session.commit()
        raise _refus_debit(decision)

    identifiant = _identifiant_du_jeton(request)
    if identifiant:
        decision = rate_limit.autorise(
            session,
            scope="user",
            cle=identifiant,
            plafond=settings.rate_limit_user_per_minute,
            fenetre_s=rate_limit.FENETRE_MINUTE,
        )
        if not decision.autorise:
            session.commit()
            raise _refus_debit(decision)

        decision = rate_limit.autorise(
            session,
            scope="user_day",
            cle=identifiant,
            plafond=settings.rate_limit_user_per_day,
            fenetre_s=rate_limit.FENETRE_JOUR,
        )
        if not decision.autorise:
            session.commit()
            raise _refus_debit(decision)

    # Le compteur est validé **immédiatement** : il doit compter la
    # requête même si la route échoue ensuite, et si le client abandonne.
    session.commit()


def limitation_debit_authentification(
    request: Request,
    session: Session = Depends(get_db),
) -> None:
    """Plafonne les tentatives de connexion, plus strictement.

    Une connexion est un essai de mot de passe : la limite générale par
    adresse IP laisse passer trop de tentatives pour être une protection.
    Celle-ci est **dix fois** plus basse, et s'applique en plus de la
    limite générale.
    """
    adresse = rate_limit.pseudonyme_adresse(_adresse_client(request))
    decision = rate_limit.autorise(
        session,
        scope="ip_auth",
        cle=adresse,
        plafond=settings.rate_limit_ip_auth_per_minute,
        fenetre_s=rate_limit.FENETRE_MINUTE,
    )
    if not decision.autorise:
        session.commit()
        raise _refus_debit(decision)
    session.commit()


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


def exiger_second_facteur(utilisateur: User) -> None:
    """Refuse l'accès aux espaces métier quand le second facteur manque.

    Un rôle qui décide — administrateur, ressources humaines — ne décide
    pas derrière un seul mot de passe. Tant que le second facteur n'est
    pas activé, la seule chose que ce compte peut faire, c'est
    l'activer : c'est pourquoi `/auth/me` et `/auth/mfa/*` restent
    accessibles — ils ne passent pas par cette garde.
    """
    from app.services import mfa

    if mfa.second_facteur_manquant(utilisateur.role, bool(utilisateur.mfa_enabled)):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                "La double authentification est exigée pour votre rôle. "
                "Activez-la depuis l'écran « Sécurité » pour accéder aux espaces métier."
            ),
        )


def require_validated_account(current_user: User = Depends(get_current_user)) -> User:
    """Garde : n'autorise que les comptes dont le rôle a été validé.

    Un compte inscrit attend une décision administrative : il peut lire son
    propre profil, mais pas les espaces métier. Le serveur est l'autorité :
    c'est lui qui refuse l'accès, pas l'écran qui le fait.

    La garde applique aussi l'exigence de **double authentification** :
    un rôle qui décide doit avoir activé son second facteur.
    """
    if current_user.role_validated_at is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Votre compte attend la validation d'un administrateur.",
        )
    exiger_second_facteur(current_user)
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
