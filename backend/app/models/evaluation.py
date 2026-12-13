"""Évaluations, résultats, certificats et remédiations."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import (
    Base,
    JSONType,
    TenantMixin,
    TimestampMixin,
    UUIDPrimaryKeyMixin,
    enum_type,
)
from app.models.enums import (
    EvaluationMethod,
    EvaluationOrigin,
    EvaluationStatus,
    RemediationStatus,
    TrainingFormat,
)


class Evaluation(Base, UUIDPrimaryKeyMixin, TimestampMixin, TenantMixin):
    """Épreuve choisie après la formation, avec son document et ses réponses."""

    __tablename__ = "evaluations"
    __table_args__ = (CheckConstraint("duration_minutes > 0", name="duration_positive"),)

    request_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("training_requests.id", ondelete="CASCADE"), nullable=False, index=True
    )
    employee_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    method: Mapped[EvaluationMethod] = mapped_column(
        enum_type(EvaluationMethod, "evaluation_method"), nullable=False
    )
    status: Mapped[EvaluationStatus] = mapped_column(
        enum_type(EvaluationStatus, "evaluation_status"),
        nullable=False,
        default=EvaluationStatus.EN_FILE,
        index=True,
    )
    document: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False, default=dict)
    answers: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False, default=dict)
    duration_minutes: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=30)
    draft_saved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    opened_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    #: Origine de l'épreuve : règles du serveur, ou composition par un agent.
    #: Décidée par le serveur, jamais recopiée depuis la sortie du modèle.
    origin: Mapped[EvaluationOrigin] = mapped_column(
        enum_type(EvaluationOrigin, "evaluation_origin"),
        nullable=False,
        default=EvaluationOrigin.DETERMINISTE,
        comment="Origine de l'épreuve : règles du serveur ou composition par un agent",
    )
    #: Exécution d'agent ayant composé l'épreuve. Elle est **effacée** si la
    #: trace d'exécution disparaît : l'épreuve, elle, reste valable.
    generator_run_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("agent_runs.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
        comment="Exécution d'agent ayant composé l'épreuve",
    )


class EvaluationRecord(Base, UUIDPrimaryKeyMixin, TenantMixin):
    """Correction : score pondéré sur 100, seuil et exigences éliminatoires."""

    __tablename__ = "evaluation_records"
    __table_args__ = (
        UniqueConstraint("evaluation_id", name="uq_evaluation_records_evaluation_id"),
        CheckConstraint("score BETWEEN 0 AND 100", name="score_range"),
    )

    evaluation_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("evaluations.id", ondelete="CASCADE"), nullable=False
    )
    request_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("training_requests.id", ondelete="CASCADE"), nullable=False, index=True
    )
    employee_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    score: Mapped[float] = mapped_column(Float, nullable=False)
    passed: Mapped[bool] = mapped_column(nullable=False)
    blocking_failures: Mapped[list[Any]] = mapped_column(JSONType, nullable=False, default=list)
    criterion_results: Mapped[list[Any]] = mapped_column(JSONType, nullable=False, default=list)
    report: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False, default=dict)
    corrected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class Certificate(Base, UUIDPrimaryKeyMixin, TenantMixin):
    """Certificat interne, émis uniquement après réussite de l'évaluation."""

    __tablename__ = "certificates"
    __table_args__ = (
        UniqueConstraint("request_id", name="uq_certificates_request_id"),
        UniqueConstraint("evaluation_id", name="uq_certificates_evaluation_id"),
        UniqueConstraint("serial", name="uq_certificates_serial"),
    )

    employee_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    request_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("training_requests.id", ondelete="CASCADE"), nullable=False
    )
    evaluation_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("evaluations.id", ondelete="CASCADE"), nullable=False
    )
    formation_title: Mapped[str] = mapped_column(String(255), nullable=False)
    skill_label: Mapped[str] = mapped_column(String(160), nullable=False)
    method: Mapped[EvaluationMethod] = mapped_column(
        enum_type(EvaluationMethod, "certificate_method"), nullable=False
    )
    format: Mapped[TrainingFormat] = mapped_column(
        enum_type(TrainingFormat, "certificate_format"), nullable=False
    )
    score: Mapped[float] = mapped_column(Float, nullable=False)
    level_before: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    level_after: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    criteria: Mapped[list[Any]] = mapped_column(JSONType, nullable=False, default=list)
    #: Dossier de certification rédigé par l'agent, **après** délivrance.
    #:
    #: Vide tant que le dossier n'a pas été rédigé : le certificat est
    #: alors valable sans dossier, et l'interface le dit. Le dossier ne
    #: contient aucune donnée de délivrance : le numéro de série et
    #: l'horodatage restent des colonnes.
    dossier: Mapped[dict[str, Any]] = mapped_column(
        JSONType,
        nullable=False,
        default=dict,
        comment="Dossier de certification rédigé après la délivrance",
    )
    serial: Mapped[str] = mapped_column(String(64), nullable=False)
    issued_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    #: Date de révocation. `NULL` signifie « valide » : un certificat délivré
    #: n'est jamais supprimé, il est révoqué, et la ligne reste consultable.
    revoked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="Revocation du certificat (NULL = valide)",
    )
    #: Motif de révocation, sans donnée personnelle.
    revoked_reason: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
        comment="Motif de revocation, sans donnee personnelle",
    )


class Remediation(Base, UUIDPrimaryKeyMixin, TenantMixin):
    """Remédiation non bloquante ouverte après un échec, close après réussite."""

    __tablename__ = "remediations"

    employee_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    request_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("training_requests.id", ondelete="CASCADE"), nullable=False, index=True
    )
    evaluation_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("evaluations.id", ondelete="SET NULL"), nullable=True
    )
    status: Mapped[RemediationStatus] = mapped_column(
        enum_type(RemediationStatus, "remediation_status"),
        nullable=False,
        default=RemediationStatus.OPEN,
    )
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    program: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
