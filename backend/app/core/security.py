"""Sécurité : hachage des mots de passe, jetons d'accès et de rafraîchissement."""

import hashlib
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from app.core.config import settings

_hasher = PasswordHasher()

MIN_PASSWORD_LENGTH = 10
MIN_PASSWORD_LETTERS = 1
MIN_PASSWORD_DIGITS = 1


class TokenError(Exception):
    """Jeton d'accès absent, invalide ou expiré."""


def hash_password(password: str) -> str:
    """Hache un mot de passe avec Argon2id. Le clair n'est jamais stocké."""
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    """Vérifie un mot de passe face à son hachage, sans jamais lever d'exception."""
    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def check_password_policy(password: str) -> str | None:
    """Renvoie un message français si le mot de passe est trop faible."""
    if len(password) < MIN_PASSWORD_LENGTH:
        return f"Le mot de passe doit contenir au moins {MIN_PASSWORD_LENGTH} caractères."
    if sum(character.isalpha() for character in password) < MIN_PASSWORD_LETTERS:
        return "Le mot de passe doit contenir au moins une lettre."
    if sum(character.isdigit() for character in password) < MIN_PASSWORD_DIGITS:
        return "Le mot de passe doit contenir au moins un chiffre."
    return None


def create_access_token(
    user_id: uuid.UUID,
    role: str,
    employee_id: str | None,
    organization_id: uuid.UUID,
) -> str:
    """Crée un jeton d'accès JWT de courte durée.

    Le jeton porte l'**organisation** du compte. C'est ce qui permet au
    serveur de savoir, avant toute lecture en base, pour quelle entreprise
    la requête est exécutée : le cloisonnement est ainsi posé avant le
    premier `SELECT`, et non déduit après coup d'une ligne déjà lue.

    L'organisation provient de la base et le jeton est signé : un client
    ne peut pas choisir l'organisation dans laquelle il veut être lu.
    """
    now = datetime.now(UTC)
    payload: dict[str, Any] = {
        "sub": str(user_id),
        "role": role,
        "employee_id": employee_id,
        "organization_id": str(organization_id),
        "type": "access",
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=settings.access_token_minutes)).timestamp()),
        "jti": uuid.uuid4().hex,
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str) -> dict[str, Any]:
    """Vérifie la signature et l'expiration d'un jeton d'accès."""
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret,
            algorithms=[settings.jwt_algorithm],
        )
    except jwt.PyJWTError as error:
        raise TokenError("Session invalide ou expirée.") from error
    if payload.get("type") != "access":
        raise TokenError("Type de jeton inattendu.")
    return payload


def organization_from_token(payload: dict[str, Any]) -> uuid.UUID | None:
    """Organisation portée par un jeton d'accès, si elle y figure.

    Un jeton émis avant la mise en place du cloisonnement ne porte pas
    cette revendication : il est refusé. Le serveur ne devine pas
    l'organisation, il la vérifie.
    """
    brut = payload.get("organization_id")
    if not brut:
        return None
    try:
        return uuid.UUID(str(brut))
    except (TypeError, ValueError):
        return None


def new_refresh_token() -> str:
    """Jeton de rafraîchissement opaque, transmis au client une seule fois."""
    return secrets.token_urlsafe(48)


def hash_token(token: str) -> str:
    """Empreinte SHA-256 du jeton de rafraîchissement : rien d'autre n'est stocké."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def refresh_expiry() -> datetime:
    return datetime.now(UTC) + timedelta(days=settings.refresh_token_days)
