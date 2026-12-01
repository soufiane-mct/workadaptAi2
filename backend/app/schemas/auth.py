"""Contrats d'authentification."""

import re
from typing import TYPE_CHECKING
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.enums import Role

if TYPE_CHECKING:
    from app.models import User

EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class RegisterInput(BaseModel):
    """Inscription : identité, mot de passe et rôle choisi."""

    model_config = ConfigDict(str_strip_whitespace=True)

    email: str = Field(min_length=5, max_length=320)
    password: str = Field(min_length=1, max_length=200)
    first_name: str = Field(min_length=1, max_length=80)
    last_name: str = Field(min_length=1, max_length=80)
    role: Role
    department: str | None = Field(default=None, max_length=120)
    job_title: str | None = Field(default=None, max_length=160)

    @field_validator("email")
    @classmethod
    def email_normalise(cls, value: str) -> str:
        normalise = value.strip().lower()
        if not EMAIL_PATTERN.match(normalise):
            raise ValueError("Adresse e-mail invalide.")
        return normalise


class LoginInput(BaseModel):
    """Connexion d'un compte existant."""

    model_config = ConfigDict(str_strip_whitespace=True)

    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=1, max_length=200)

    @field_validator("email")
    @classmethod
    def email_normalise(cls, value: str) -> str:
        return value.strip().lower()


class RefreshInput(BaseModel):
    """Échange d'un jeton de rafraîchissement."""

    refresh_token: str = Field(min_length=20, max_length=200)


class LogoutInput(BaseModel):
    """Fermeture de session : le jeton de rafraîchissement est révoqué."""

    refresh_token: str = Field(min_length=20, max_length=200)


class TokenPair(BaseModel):
    """Jetons d'accès et de rafraîchissement."""

    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int


class UserOut(BaseModel):
    """Compte tel que le frontend le consomme."""

    id: UUID
    email: str
    full_name: str
    role: Role
    employee_id: str | None
    department: str | None
    job_title: str | None
    role_source: str
    role_validated: bool

    @classmethod
    def from_user(cls, user: "User") -> "UserOut":
        """Construit la vue publique d'un compte, sans aucun secret."""
        return cls(
            id=user.id,
            email=user.email,
            full_name=user.full_name,
            role=user.role,
            employee_id=user.employee_id,
            department=user.department,
            job_title=user.job_title,
            role_source=user.role_source.value,
            role_validated=user.role_validated_at is not None,
        )
