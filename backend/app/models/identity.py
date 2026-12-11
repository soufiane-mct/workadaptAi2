"""Identité : comptes, jetons de session et appareils de collecte."""

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TenantMixin, TimestampMixin, UUIDPrimaryKeyMixin, enum_type
from app.models.enums import Role, RoleSource


class User(Base, UUIDPrimaryKeyMixin, TimestampMixin, TenantMixin):
    """Compte de connexion. Le rôle est validé côté serveur."""

    __tablename__ = "users"
    __table_args__ = (
        UniqueConstraint("email", name="uq_users_email"),
        UniqueConstraint("organization_id", "employee_id", name="uq_users_employee_id"),
    )

    email: Mapped[str] = mapped_column(String(320), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[Role] = mapped_column(enum_type(Role, "user_role"), nullable=False)
    # Origine du rôle : elle est décidée par le serveur, jamais par le client.
    role_source: Mapped[RoleSource] = mapped_column(
        enum_type(RoleSource, "user_role_source"),
        nullable=False,
        server_default="DEMO",
    )
    # Horodatage de la dernière validation humaine du rôle (si elle a eu lieu).
    role_validated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # Motif du refus du rôle : il est présenté à la personne à sa connexion.
    role_rejection_reason: Mapped[str | None] = mapped_column(String(400), nullable=True)
    # Identifiant métier, renseigné uniquement pour les comptes EMPLOYEE.
    employee_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # Encadrant direct : au plus un par collaborateur.
    #
    # L'auto-référence porte `ON DELETE SET NULL` : retirer un compte
    # encadrant ne supprime aucun collaborateur, il le laisse simplement sans
    # encadrant. La règle « un seul encadrant direct » tient dans la colonne
    # elle-même ; le contrôle du rôle de la cible (`MANAGER` validé) est une
    # règle applicative, décidée par le serveur.
    manager_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    full_name: Mapped[str] = mapped_column(String(160), nullable=False)
    department: Mapped[str | None] = mapped_column(String(120), nullable=True)
    job_title: Mapped[str | None] = mapped_column(String(160), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class RefreshToken(Base, UUIDPrimaryKeyMixin, TimestampMixin, TenantMixin):
    """Jeton de rafraîchissement opaque : seul son hachage est conservé."""

    __tablename__ = "refresh_tokens"
    __table_args__ = (UniqueConstraint("token_hash", name="uq_refresh_tokens_token_hash"),)

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    token_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    user_agent: Mapped[str | None] = mapped_column(String(320), nullable=True)
    ip: Mapped[str | None] = mapped_column(String(64), nullable=True)


class Device(Base, UUIDPrimaryKeyMixin, TimestampMixin, TenantMixin):
    """Appareil autorisé à envoyer des événements de collecte."""

    __tablename__ = "devices"
    __table_args__ = (
        UniqueConstraint("organization_id", "device_id", name="uq_devices_device_id"),
    )

    employee_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    device_id: Mapped[str] = mapped_column(String(128), nullable=False)
    label: Mapped[str | None] = mapped_column(String(160), nullable=True)
    platform: Mapped[str | None] = mapped_column(String(64), nullable=True)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    sync_token_hash: Mapped[str | None] = mapped_column(String(128), nullable=True)
