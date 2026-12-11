"""Profil collaborateur et consentements."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, DateTime, ForeignKey, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import (
    Base,
    JSONType,
    TenantMixin,
    TimestampMixin,
    UUIDPrimaryKeyMixin,
    enum_type,
)
from app.models.enums import Domain


class EmployeeProfile(Base, UUIDPrimaryKeyMixin, TimestampMixin, TenantMixin):
    """Profil d'onboarding, strictement rattaché à un compte employé."""

    __tablename__ = "employee_profiles"
    __table_args__ = (
        UniqueConstraint(
            "organization_id",
            "employee_id",
            name="uq_employee_profiles_employee_id",
        ),
        UniqueConstraint("user_id", name="uq_employee_profiles_user_id"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    employee_id: Mapped[str] = mapped_column(String(64), nullable=False)
    first_name: Mapped[str] = mapped_column(String(80), nullable=False)
    last_name: Mapped[str] = mapped_column(String(80), nullable=False)
    email: Mapped[str] = mapped_column(String(320), nullable=False)
    department: Mapped[str | None] = mapped_column(String(120), nullable=True)
    job_title: Mapped[str | None] = mapped_column(String(160), nullable=True)
    domain: Mapped[Domain | None] = mapped_column(
        enum_type(Domain, "employee_domain"), nullable=True
    )
    tools: Mapped[list[Any]] = mapped_column(JSONType, nullable=False, default=list)
    goals: Mapped[str | None] = mapped_column(Text, nullable=True)
    cv: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
    past_trainings: Mapped[list[Any]] = mapped_column(JSONType, nullable=False, default=list)
    preferences: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False, default=dict)
    onboarding_completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class Consent(Base, UUIDPrimaryKeyMixin, TimestampMixin, TenantMixin):
    """État courant des deux consentements distincts du collaborateur."""

    __tablename__ = "consents"
    __table_args__ = (UniqueConstraint(
            "organization_id", "employee_id", name="uq_consents_employee_id"
        ),)

    employee_id: Mapped[str] = mapped_column(String(64), nullable=False)
    collect: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    share_with_supervisor: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class ConsentEvent(Base, UUIDPrimaryKeyMixin, TenantMixin):
    """Historique horodaté de chaque changement de consentement."""

    __tablename__ = "consent_events"

    employee_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    collect: Mapped[bool] = mapped_column(Boolean, nullable=False)
    share_with_supervisor: Mapped[bool] = mapped_column(Boolean, nullable=False)
    reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    changed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
