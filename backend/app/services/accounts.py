"""Règles de compte : création, authentification et sessions.

Le serveur est l'autorité : le rôle d'un compte, son identifiant métier et la
validité de sa session sont décidés ici, jamais dans le navigateur.
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import jwt
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import (
    check_password_policy,
    create_access_token,
    hash_password,
    hash_token,
    new_refresh_token,
    refresh_expiry,
    verify_password,
)
from app.core.tenant import (
    contexte_organization,
    email_deja_utilisee,
    resolution_identite,
    resoudre_compte_par_email,
)
from app.models import (
    AuditEntry,
    Consent,
    EmployeeProfile,
    RefreshToken,
    User,
)
from app.models.enums import Role, RoleSource
from app.schemas.auth import RegisterInput, TokenPair, UserOut


class AccountAlreadyExists(Exception):
    """Un compte utilise déjà cette adresse e-mail."""


class AccountRejected(Exception):
    """Le rôle demandé a été refusé : le motif est présenté à la personne."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class ApprovalNotAllowed(Exception):
    """L'approbateur n'a pas le droit de décider de ce rôle."""


class InvalidCredentials(Exception):
    """Adresse e-mail ou mot de passe incorrect."""


class InvalidRefreshToken(Exception):
    """Jeton de rafraîchissement inconnu, révoqué ou expiré."""


class WeakPassword(Exception):
    """Le mot de passe ne respecte pas la politique de sécurité."""


class UnknownAccount(Exception):
    """Le compte visé n'existe pas ou n'est plus actif."""


class AccountAlreadyDecided(Exception):
    """Le rôle du compte a déjà été décidé : il ne figure plus dans la file.

    Le message est en français : il est présenté à l'administrateur, qui doit
    comprendre *pourquoi* la décision est sans effet, au lieu de lire un
    « compte introuvable » trompeur.
    """


def next_employee_id(session: Session) -> str:
    """Attribue le prochain identifiant métier aux collaborateurs."""
    numbers: list[int] = []
    for (value,) in session.execute(select(User.employee_id).where(User.employee_id.is_not(None))):
        if value and value.startswith("emp-") and value[4:].isdigit():
            numbers.append(int(value[4:]))
    return f"emp-{max(numbers) + 1:04d}" if numbers else "emp-0001"


def register_account(session: Session, data: RegisterInput) -> User:
    """Crée un compte serveur.

    Le rôle demandé est enregistré, mais il reste **en attente** : il porte la
    mention `SELF` et ne devient utilisable qu'après une validation
    administrative.
    """
    policy_error = check_password_policy(data.password)
    if policy_error:
        raise WeakPassword(policy_error)

    if email_deja_utilisee(session, data.email):
        raise AccountAlreadyExists()

    employee_id = next_employee_id(session) if data.role == Role.EMPLOYEE else None
    full_name = f"{data.first_name} {data.last_name}".strip()

    user = User(
        email=data.email,
        password_hash=hash_password(data.password),
        role=data.role,
        role_source=RoleSource.SELF,
        role_validated_at=None,
        employee_id=employee_id,
        full_name=full_name,
        department=data.department,
        job_title=data.job_title,
        is_active=True,
    )
    session.add(user)
    session.flush()

    if employee_id:
        session.add(
            EmployeeProfile(
                user_id=user.id,
                employee_id=employee_id,
                first_name=data.first_name,
                last_name=data.last_name,
                email=data.email,
                department=data.department,
                job_title=data.job_title,
                tools=[],
                past_trainings=[],
                preferences={},
            )
        )
        session.add(
            Consent(
                employee_id=employee_id,
                collect=False,
                share_with_supervisor=False,
            )
        )

    session.add(
        AuditEntry(
            actor=data.email,
            action="Inscription",
            target=str(user.id),
            detail=(
                f"Compte créé avec le rôle {data.role.value} (validation administrateur en attente)"
            ),
            employee_id=employee_id,
            at=datetime.now(UTC),
        )
    )
    session.commit()
    session.refresh(user)
    return user


def authenticate_user(session: Session, email: str, password: str) -> User:
    """Vérifie les identifiants et renvoie le compte actif.

    Le mot de passe est vérifié avant tout : un compte refusé ne doit pas
    être identifiable sans les bons identifiants.

    La recherche du compte se fait **hors cloisonnement**, sur l'adresse
    e-mail : c'est la seule façon de connaître l'organisation avant la
    connexion. Le compte est ensuite relu **dans** son organisation, et
    c'est cette organisation qui sert pour la suite de la requête.
    """
    adresse = email.strip().lower()
    resolution = resoudre_compte_par_email(session, adresse)
    if resolution is None:
        raise InvalidCredentials()
    user_id, organisation = resolution

    with contexte_organization(organisation):
        user = session.get(User, user_id)
        if user is None or not verify_password(password, user.password_hash):
            raise InvalidCredentials()
        if user.role_rejection_reason:
            raise AccountRejected(user.role_rejection_reason)
        if not user.is_active:
            raise InvalidCredentials()
        user.last_login_at = datetime.now(UTC)
        session.commit()
        session.refresh(user)
        return user


def issue_token_pair(session: Session, user: User) -> TokenPair:
    """Crée un couple access + refresh et n'enregistre que l'empreinte du refresh.

    Le jeton d'accès porte l'**organisation** du compte : le serveur
    saura ainsi, avant toute lecture, pour quelle entreprise il travaille.
    """
    access_token = create_access_token(
        user.id, user.role.value, user.employee_id, user.organization_id
    )
    refresh_token = new_refresh_token()
    with contexte_organization(user.organization_id):
        session.add(
            RefreshToken(
                user_id=user.id,
                token_hash=hash_token(refresh_token),
                expires_at=refresh_expiry(),
            )
        )
        session.commit()
    return TokenPair(
        access_token=access_token,
        refresh_token=refresh_token,
        expires_in=settings.access_token_minutes * 60,
    )


# --------------------------------------------------------------------------
# Double authentification
# --------------------------------------------------------------------------


def creer_defi_mfa(user: User) -> str:
    """Crée le défi qui identifie le compte à vérifier.

    Le défi ne porte **aucun secret** : il indique seulement *quel* compte
    doit fournir un code, et il expire en quelques minutes. Il est signé
    par le serveur, donc il ne peut pas être fabriqué.
    """
    maintenant = datetime.now(UTC)
    payload = {
        "sub": str(user.id),
        "organization_id": str(user.organization_id),
        "type": "mfa",
        "iat": int(maintenant.timestamp()),
        "exp": int((maintenant + timedelta(minutes=settings.mfa_challenge_minutes)).timestamp()),
        "jti": uuid.uuid4().hex,
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


@dataclass(frozen=True)
class DefiMfa:
    """Ce que porte le défi de double authentification.

    Il porte deux identifiants : le compte à vérifier et son
    organisation. Les deux sont utiles : le compte est relu **dans** son
    organisation, et le journal d'audit — qui est une donnée
    cloisonnée — est écrit dans cette même organisation.
    """

    #: Compte à vérifier.
    user_id: uuid.UUID
    #: Organisation à laquelle ce compte appartient.
    organization_id: uuid.UUID


def lire_defi_mfa(defi: str) -> DefiMfa:
    """Relit le défi et renvoie le compte à vérifier, et son organisation."""
    try:
        payload = jwt.decode(
            defi,
            settings.jwt_secret,
            algorithms=[settings.jwt_algorithm],
        )
    except jwt.PyJWTError as error:
        raise InvalidRefreshToken(
            "La demande de vérification a expiré. Reconnectez-vous."
        ) from error
    if payload.get("type") != "mfa":
        raise InvalidRefreshToken("La demande de vérification n'est pas valide.")
    try:
        return DefiMfa(
            user_id=uuid.UUID(str(payload["sub"])),
            organization_id=uuid.UUID(str(payload["organization_id"])),
        )
    except (KeyError, ValueError, TypeError) as error:
        raise InvalidRefreshToken("La demande de vérification n'est pas valide.") from error


def rotate_token_pair(session: Session, refresh_token: str) -> TokenPair:
    """Échange un jeton de rafraîchissement : l'ancien est immédiatement révoqué.

    Comme pour la connexion, la recherche du jeton se fait hors
    cloisonnement : l'organisation n'est connue qu'après avoir retrouvé
    le jeton, grâce à la ligne qui le porte.
    """
    with resolution_identite():
        stored = session.scalar(
            select(RefreshToken).where(RefreshToken.token_hash == hash_token(refresh_token))
        )
    if stored is None or stored.revoked_at is not None:
        raise InvalidRefreshToken()
    if stored.expires_at <= datetime.now(UTC):
        raise InvalidRefreshToken()

    with contexte_organization(stored.organization_id):
        user = session.get(User, stored.user_id)
        if user is None or not user.is_active:
            raise InvalidRefreshToken()

        stored.revoked_at = datetime.now(UTC)
        session.commit()
        return issue_token_pair(session, user)


def revoke_refresh_token(session: Session, refresh_token: str, user_id: uuid.UUID) -> None:
    """Révoque un jeton de rafraîchissement appartenant au compte connecté."""
    stored = session.scalar(
        select(RefreshToken).where(RefreshToken.token_hash == hash_token(refresh_token))
    )
    if stored is None or stored.user_id != user_id:
        raise InvalidRefreshToken()
    if stored.revoked_at is None:
        stored.revoked_at = datetime.now(UTC)
        session.commit()


def _approver_can_decide(approver: User, target: User) -> None:
    """Vérifie que l'approbateur a le droit de décider du rôle visé.

    Deux niveaux d'approbation :

    - la racine plateforme (`DEMO`) approuve tout, y compris un compte
      administrateur ;
    - un administrateur validé (`ADMIN`) approuve les rôles collaborateur,
      encadrant et RH, mais jamais un compte administrateur.

    Un compte ne décide jamais de son propre rôle, et un compte encore en
    attente (`SELF`) ne décide de rien.
    """
    if approver.id == target.id:
        raise ApprovalNotAllowed("Vous ne pouvez pas décider du rôle de votre propre compte.")
    if approver.role_source == RoleSource.SELF:
        raise ApprovalNotAllowed(
            "Votre compte doit être validé par un administrateur avant de décider d'un rôle."
        )
    if approver.role_source == RoleSource.ADMIN and target.role == Role.ADMIN:
        raise ApprovalNotAllowed(
            "Seul un administrateur de la plateforme peut décider d'un compte administrateur."
        )


def validate_role(session: Session, user_id: uuid.UUID, approver: User) -> User:
    """Un administrateur valide le rôle d'un compte : le serveur tranche.

    Seuls les comptes **actifs** peuvent être validés : un rôle déjà refusé
    n'est pas rejouable, et l'administrateur en est informé explicitement
    plutôt que de lire un « compte introuvable » trompeur.
    """
    user = session.get(User, user_id)
    if user is None:
        raise UnknownAccount()
    # L'autorisation passe avant l'état : un compte ne peut jamais décider de
    # son propre rôle, même si sa propre demande est déjà tranchée.
    _approver_can_decide(approver, user)
    if not user.is_active:
        raise AccountAlreadyDecided(
            "Le rôle demandé a été refusé : ce compte ne peut plus être validé."
        )
    now = datetime.now(UTC)
    user.role_source = RoleSource.ADMIN
    user.role_validated_at = now
    user.role_rejection_reason = None
    session.add(
        AuditEntry(
            actor=approver.email,
            action="Validation de rôle",
            target=str(user.id),
            detail=f"Rôle {user.role.value} validé par un administrateur",
            employee_id=user.employee_id,
            at=now,
        )
    )
    session.commit()
    session.refresh(user)
    return user


def refuse_role(session: Session, user_id: uuid.UUID, reason: str, approver: User) -> User:
    """Un administrateur refuse le rôle demandé : le compte est désactivé.

    Le motif est conservé : il est présenté à la personne concernée au moment
    de sa connexion, et retiré si le rôle est validé plus tard.

    Un rôle déjà refusé n'est pas rejouable : le motif présenté reste le
    premier motif, et le compte ne peut pas être refusé deux fois.
    """
    user = session.get(User, user_id)
    if user is None:
        raise UnknownAccount()
    _approver_can_decide(approver, user)
    if not user.is_active:
        raise AccountAlreadyDecided("Le rôle demandé a déjà été refusé.")
    now = datetime.now(UTC)
    user.is_active = False
    user.role_rejection_reason = reason
    session.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user.id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=now)
    )
    session.add(
        AuditEntry(
            actor=approver.email,
            action="Refus de rôle",
            target=str(user.id),
            detail=f"Rôle {user.role.value} refusé : {reason}",
            employee_id=user.employee_id,
            at=now,
        )
    )
    session.commit()
    session.refresh(user)
    return user


def pending_accounts(session: Session) -> list[User]:
    """Comptes dont le rôle demande encore une décision administrative.

    La file est établie par le serveur : le frontend ne la recalcule pas.
    """
    return list(
        session.scalars(
            select(User)
            .where(User.role_validated_at.is_(None), User.is_active.is_(True))
            .order_by(User.created_at)
        ).all()
    )


def user_payload(user: User) -> UserOut:
    """Vue publique d'un compte, sans aucun secret."""
    return UserOut.from_user(user)
