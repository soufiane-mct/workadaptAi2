"""Compétences, estimations, écarts et preuves observées."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    Computed,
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
    CollectionSource,
    GapBasis,
    GapLifecycle,
    GapPriority,
    InferenceOrigin,
    SkillChangeCause,
    SkillSource,
)


class Skill(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Référentiel des compétences suivies."""

    __tablename__ = "skills"
    __table_args__ = (UniqueConstraint("code", name="uq_skills_code"),)

    code: Mapped[str] = mapped_column(String(64), nullable=False)
    label: Mapped[str] = mapped_column(String(160), nullable=False)
    category: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)


class SkillEstimate(Base, UUIDPrimaryKeyMixin, TimestampMixin, TenantMixin):
    """Niveau estimé d'un collaborateur sur une compétence, avec sa cible."""

    __tablename__ = "skill_estimates"
    __table_args__ = (
        UniqueConstraint(
            "organization_id",
            "employee_id",
            "skill_id",
            name="uq_skill_estimates_owner_skill",
        ),
        CheckConstraint("level BETWEEN 0 AND 100", name="level_range"),
        CheckConstraint("target BETWEEN 0 AND 100", name="target_range"),
        CheckConstraint("confidence BETWEEN 0 AND 1", name="confidence_range"),
    )

    employee_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    skill_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("skills.id", ondelete="CASCADE"), nullable=False, index=True
    )
    level: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    target: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    confidence: Mapped[float] = mapped_column(Float, nullable=False, default=0.5)
    trend: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0)
    source: Mapped[SkillSource] = mapped_column(
        enum_type(SkillSource, "skill_source"), nullable=False
    )
    last_assessed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class SkillEstimateHistory(Base, UUIDPrimaryKeyMixin, TenantMixin):
    """Trace de chaque évolution de niveau, jamais réécrite."""

    __tablename__ = "skill_estimate_history"

    employee_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    skill_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("skills.id", ondelete="CASCADE"), nullable=False, index=True
    )
    previous_level: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    new_level: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    cause: Mapped[SkillChangeCause] = mapped_column(
        enum_type(SkillChangeCause, "skill_change_cause"), nullable=False
    )
    confidence: Mapped[float] = mapped_column(Float, nullable=False, default=0.5)
    evidence_ids: Mapped[list[Any]] = mapped_column(JSONType, nullable=False, default=list)
    at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class SkillGap(Base, UUIDPrimaryKeyMixin, TimestampMixin, TenantMixin):
    """Écart actionnable. `gap` est calculé par PostgreSQL, jamais saisi.

    `basis` distingue deux réalités :

    - `VERIFIED` : l'écart repose sur une évaluation ou une formation. Il
      chiffre un déficit réel et il alimente les besoins RH ;
    - `EXPOSITION` : seule une activité a été observée sur le poste. Le
      déficit est alors nul par construction : une exposition ne génère jamais
      de déficit numérique, et l'écart n'est jamais présenté comme vérifié.
    """

    __tablename__ = "skill_gaps"
    __table_args__ = (
        CheckConstraint("current_level BETWEEN 0 AND 100", name="current_level_range"),
        CheckConstraint("target_level BETWEEN 0 AND 100", name="target_level_range"),
    )

    employee_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    skill_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("skills.id", ondelete="CASCADE"), nullable=False, index=True
    )
    current_level: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    target_level: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    basis: Mapped[GapBasis] = mapped_column(
        enum_type(GapBasis, "gap_basis"),
        nullable=False,
        server_default=GapBasis.VERIFIED.value,
        default=GapBasis.VERIFIED,
    )
    gap: Mapped[int] = mapped_column(
        SmallInteger,
        Computed(
            "CASE WHEN basis = 'EXPOSITION' THEN 0 "
            "ELSE GREATEST(0, target_level - current_level) END",
            persisted=True,
        ),
    )
    priority: Mapped[GapPriority] = mapped_column(
        enum_type(GapPriority, "gap_priority"), nullable=False
    )
    priority_updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    confidence: Mapped[float] = mapped_column(Float, nullable=False, default=0.5)
    inference: Mapped[str] = mapped_column(Text, nullable=False)
    sources: Mapped[list[Any]] = mapped_column(JSONType, nullable=False, default=list)
    recommended_formats: Mapped[list[Any]] = mapped_column(JSONType, nullable=False, default=list)
    status: Mapped[GapLifecycle] = mapped_column(
        enum_type(GapLifecycle, "gap_lifecycle"),
        nullable=False,
        default=GapLifecycle.NOUVEAU,
    )
    request_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True)
    detected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # -- Traçabilité de l'inférence ---------------------------------------
    #
    # L'inférence affichée porte toujours son origine : une déduction
    # rédigée par un agent et une règle du serveur ne se confondent jamais.
    # Ces informations sont **écrites par le serveur** : elles ne sont
    # jamais recopiées depuis la sortie du modèle.

    #: Origine de l'inférence : règle du serveur, ou rédaction par un agent.
    inference_origin: Mapped[InferenceOrigin] = mapped_column(
        enum_type(InferenceOrigin, "inference_origin"),
        nullable=False,
        server_default=InferenceOrigin.DETERMINISTE.value,
        default=InferenceOrigin.DETERMINISTE,
        comment="Origine de l'inférence : règle du serveur ou rédaction par un agent",
    )
    #: Modèle **réellement** utilisé, quand l'inférence vient d'un agent.
    inference_model: Mapped[str | None] = mapped_column(
        String(120),
        nullable=True,
        comment="Modèle réellement utilisé pour produire l'inférence",
    )
    #: Date de production de l'inférence.
    inference_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="Date de production de l'inférence",
    )
    #: Exécution d'agent à l'origine de l'inférence.
    #:
    #: Elle est **effacée** si la trace d'exécution disparaît : l'inférence,
    #: elle, reste affichée telle quelle.
    inference_run_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("agent_runs.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
        comment="Exécution d'agent ayant produit l'inférence",
    )
    #: Empreinte du contenu de l'écart au moment de l'inférence.
    #:
    #: C'est la clé de **cache** : à contenu identique, l'inférence n'est
    #: pas régénérée. À contenu modifié — niveau, faits, divergence — elle
    #: l'est.
    inference_hash: Mapped[str | None] = mapped_column(
        String(64),
        nullable=True,
        index=True,
        comment="Empreinte du contenu de l'écart au moment de l'inférence",
    )
    #: Faits **cités** par l'inférence, avec leur portée.
    inference_sources: Mapped[list[Any]] = mapped_column(
        JSONType,
        nullable=False,
        default=list,
        comment="Faits cités par l'inférence, avec leur portée",
    )
    #: Divergence détectée par le serveur entre déclaration et observation.
    inference_divergence: Mapped[dict[str, Any] | None] = mapped_column(
        JSONType,
        nullable=True,
        comment="Divergence détectée par le serveur entre déclaration et observation",
    )
    #: Version du catalogue des outils **en vigueur** quand l'écart a été
    #: analysé.
    #:
    #: C'est elle qui permet de relire une analyse : le catalogue est
    #: versionné, et une analyse cite la version qu'elle a utilisée.
    catalogue_version: Mapped[str | None] = mapped_column(
        String(32),
        nullable=True,
        index=True,
        comment="Version du catalogue des outils utilisée par l'analyse",
    )


class Evidence(Base, UUIDPrimaryKeyMixin, TimestampMixin, TenantMixin):
    """Fait observé, horodaté et sourcé qui appuie une estimation."""

    __tablename__ = "evidence"

    employee_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    gap_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("skill_gaps.id", ondelete="SET NULL"), nullable=True, index=True
    )
    source: Mapped[CollectionSource] = mapped_column(
        enum_type(CollectionSource, "evidence_source"), nullable=False
    )
    label: Mapped[str] = mapped_column(String(255), nullable=False)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    verified: Mapped[bool] = mapped_column(nullable=False, default=False)
    weight: Mapped[float] = mapped_column(Float, nullable=False, default=0.5)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False, default=dict)
