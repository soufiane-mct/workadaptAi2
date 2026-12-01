"""Règles de compte : création, authentification et sessions.

Le serveur est l'autorité : le rôle d'un compte, son identifiant métier et la
validité de sa session sont décidés ici, jamais dans le navigateur.
"""

import uuid
from datetime import UTC, datetime

from sqlalchemy import select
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


class InvalidCredentials(Exception):
    """Adresse e-mail ou mot de passe incorrect."""


class InvalidRefreshToken(Exception):
    """Jeton de rafraîchissement inconnu, révoqué ou expiré."""


class WeakPassword(Exception):
    """Le mot de passe ne respecte pas la politique de sécurité."""


class UnknownAccount(Exception):
    """Le compte visé n'existe pas ou n'est plus actif."""


def next_employee_id(session: Session) -> str:
    """Attribue le prochain identifiant métier aux collaborateurs."""
    numbers: list[int] = []
    for (value,) in session.execute(select(User.employee_id).where(User.employee_id.is_not(None))):
        if value and value.startswith("emp-") and value[4:].isdigit():
            numbers.append(int(value[4:]))
    return f"emp-{max(numbers) + 1:04d}" if numbers else "emp-0001"


def register_account(session: Session, data: RegisterInput) -> User:
    """Crée un compte serveur.

    En démonstration, le rôle demandé est accordé par le serveur et journalisé
    dans l'audit : il porte la mention `SELF` et attend une validation
    administrative.
    """
    policy_error = check_password_policy(data.password)
    if policy_error:
        raise WeakPassword(policy_error)

    existing = session.scalar(select(User).where(User.email == data.email))
    if existing is not None:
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
                f"Compte créé avec le rôle {data.role.value} "
                "(démonstration locale, validation administrateur à venir)"
            ),
            employee_id=employee_id,
            at=datetime.now(UTC),
        )
    )
    session.commit()
    session.refresh(user)
    return user


def authenticate_user(session: Session, email: str, password: str) -> User:
    """Vérifie les identifiants et renvoie le compte actif."""
    user = session.scalar(select(User).where(User.email == email.strip().lower()))
    if user is None or not user.is_active:
        raise InvalidCredentials()
    if not verify_password(password, user.password_hash):
        raise InvalidCredentials()
    user.last_login_at = datetime.now(UTC)
    session.commit()
    session.refresh(user)
    return user


def issue_token_pair(session: Session, user: User) -> TokenPair:
    """Crée un couple access + refresh et n'enregistre que l'empreinte du refresh."""
    access_token = create_access_token(user.id, user.role.value, user.employee_id)
    refresh_token = new_refresh_token()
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


def rotate_token_pair(session: Session, refresh_token: str) -> TokenPair:
    """Échange un jeton de rafraîchissement : l'ancien est immédiatement révoqué."""
    stored = session.scalar(
        select(RefreshToken).where(RefreshToken.token_hash == hash_token(refresh_token))
    )
    if stored is None or stored.revoked_at is not None:
        raise InvalidRefreshToken()
    if stored.expires_at <= datetime.now(UTC):
        raise InvalidRefreshToken()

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


def validate_role(session: Session, user_id: uuid.UUID, actor: str) -> User:
    """Un administrateur valide le rôle d'un compte : le serveur tranche."""
    user = session.get(User, user_id)
    if user is None or not user.is_active:
        raise UnknownAccount()
    now = datetime.now(UTC)
    user.role_source = RoleSource.ADMIN
    user.role_validated_at = now
    session.add(
        AuditEntry(
            actor=actor,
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


def user_payload(user: User) -> UserOut:
    """Vue publique d'un compte, sans aucun secret."""
    return UserOut.from_user(user)
