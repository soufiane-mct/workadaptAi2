"""Notifications, journal d'audit, KPI et veille technologique."""

from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, Float, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import (
    Base,
    JSONType,
    TenantMixin,
    TimestampMixin,
    UUIDPrimaryKeyMixin,
    enum_type,
)
from app.models.enums import AppNotificationType


class Notification(Base, UUIDPrimaryKeyMixin, TenantMixin):
    """Notification destinée à un collaborateur ou à un ensemble de rôles."""

    __tablename__ = "notifications"

    employee_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    type: Mapped[AppNotificationType] = mapped_column(
        enum_type(AppNotificationType, "notification_type"), nullable=False
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    link: Mapped[str | None] = mapped_column(String(255), nullable=True)
    audience: Mapped[list[Any]] = mapped_column(JSONType, nullable=False, default=list)
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class AuditEntry(Base, UUIDPrimaryKeyMixin, TenantMixin):
    """Toute décision sensible est traçable, avec acteur, cible et détail."""

    __tablename__ = "audit_entries"

    actor: Mapped[str] = mapped_column(String(160), nullable=False)
    action: Mapped[str] = mapped_column(String(160), nullable=False)
    target: Mapped[str] = mapped_column(String(160), nullable=False, index=True)
    detail: Mapped[str] = mapped_column(Text, nullable=False)
    employee_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    ip: Mapped[str | None] = mapped_column(String(64), nullable=True)
    at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )


class KpiSnapshot(Base, UUIDPrimaryKeyMixin, TenantMixin):
    """Photo horodatée des 13 KPI agrégés, sans donnée nominative."""

    __tablename__ = "kpi_snapshots"

    captured_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )
    payload: Mapped[list[Any]] = mapped_column(JSONType, nullable=False, default=list)


class TechSignal(Base, UUIDPrimaryKeyMixin, TimestampMixin, TenantMixin):
    """Signal de veille rattaché à un collaborateur."""

    __tablename__ = "tech_signals"
    __table_args__ = (CheckConstraint("relevance BETWEEN 0 AND 1", name="relevance_range"),)

    employee_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    source: Mapped[str | None] = mapped_column(String(160), nullable=True)
    url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    relevance: Mapped[float] = mapped_column(Float, nullable=False, default=0.5)
    detected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
