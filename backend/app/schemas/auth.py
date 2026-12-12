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
    """Échange d'un jeton de rafraîchissement.

    En mode `cookie`, le corps est vide : le serveur lit le cookie
    `httpOnly`, que le navigateur ne peut pas lui transmettre autrement.
    """

    refresh_token: str = Field(default="", max_length=200)


class LogoutInput(BaseModel):
    """Fermeture de session : le jeton de rafraîchissement est révoqué.

    En mode `cookie`, le corps est vide : c'est le cookie qui porte la
    session à révoquer.
    """

    refresh_token: str = Field(default="", max_length=200)


class RefuseRoleIn(BaseModel):
    """Refus du rôle demandé : le motif est obligatoire et il est conservé."""

    model_config = ConfigDict(str_strip_whitespace=True)

    reason: str = Field(min_length=5, max_length=400)

    @field_validator("reason")
    @classmethod
    def motif_exploitable(cls, value: str) -> str:
        """Le motif doit pouvoir être lu et compris par la personne refusée."""
        if len(value) < 5:
            raise ValueError("Le motif du refus doit comporter au moins 5 caractères.")
        return value


class PendingAccountsOut(BaseModel):
    """Comptes en attente de validation : la file est comptée par le serveur."""

    total: int
    accounts: list["UserOut"]


class ManagerAssignmentIn(BaseModel):
    """Affectation de l'encadrant direct d'un collaborateur.

    `manager_id` à `null` retire l'affectation : le collaborateur redevient
    invisible de tout espace d'encadrement.
    """

    model_config = ConfigDict(extra="forbid")

    manager_id: UUID | None = None


class TokenPair(BaseModel):
    """Jetons d'accès et de rafraîchissement.

    En mode `cookie`, les deux jetons sont **vides** : la session vit dans
    des cookies `httpOnly` posés par le serveur, et le champ `mode` indique
    au client qu'il n'a rien à conserver.
    """

    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int
    #: Mode de session : `bearer` (jetons dans le corps) ou `cookie`.
    mode: str = "bearer"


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
    manager_id: UUID | None = None
    #: Le compte est-il encore actif ? Un rôle refusé désactive le compte.
    is_active: bool = True
    #: Motif du refus du rôle : il est présenté à la personne concernée.
    role_rejection_reason: str | None = None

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
            manager_id=user.manager_id,
            is_active=user.is_active,
            role_rejection_reason=user.role_rejection_reason,
        )


# La file en attente renvoie des comptes : le type est résolu ici, une fois
# `UserOut` défini.
PendingAccountsOut.model_rebuild()
