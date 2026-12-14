"""Modèles SQLAlchemy du domaine WorkAdapt.

Importer ce paquet suffit à peupler `Base.metadata` : Alembic autogénère alors
le schéma complet, et les tests peuvent le créer ou le comparer.
"""

from app.db.base import Base
from app.models.agents import AgentArtifact, AgentJob, AgentPrompt, AgentRun
from app.models.catalogue import CatalogueProposal, CatalogueVersion, WebSearchRun
from app.models.collection import CollectionEvent, CollectionRun, DataSource
from app.models.enums import (
    AgentJobStatus,
    AgentRunStatus,
    AppNotificationType,
    CollectionEventType,
    CollectionRunKind,
    CollectionRunStatus,
    CollectionSource,
    DataSourceStatus,
    Domain,
    EvaluationMethod,
    EvaluationStatus,
    GapBasis,
    GapLifecycle,
    GapPriority,
    ProposalOrigin,
    ProposalStatus,
    RemediationStatus,
    Role,
    RoleSource,
    SkillChangeCause,
    SkillSource,
    TrainingFormat,
    TrainingRequestStatus,
    WebProvider,
    WebSearchStatus,
)
from app.models.evaluation import (
    Certificate,
    Evaluation,
    EvaluationRecord,
    Remediation,
)
from app.models.identity import Device, RefreshToken, User
from app.models.operations import (
    AuditEntry,
    KpiSnapshot,
    Notification,
    RateLimitCounter,
    TechSignal,
)
from app.models.organization import Organization
from app.models.profile import Consent, ConsentEvent, EmployeeProfile
from app.models.skills import (
    Evidence,
    MarketRequirement,
    Skill,
    SkillEstimate,
    SkillEstimateHistory,
    SkillGap,
)
from app.models.training import (
    Program,
    StepEvidence,
    TrainingProgress,
    TrainingRequest,
    TutorTurn,
)

__all__ = [
    "AgentArtifact",
    "AgentJob",
    "AgentJobStatus",
    "AgentPrompt",
    "AgentRun",
    "AgentRunStatus",
    "AppNotificationType",
    "AuditEntry",
    "Base",
    "Certificate",
    "CatalogueProposal",
    "CatalogueVersion",
    "CollectionEvent",
    "CollectionEventType",
    "CollectionRun",
    "CollectionRunKind",
    "CollectionRunStatus",
    "CollectionSource",
    "Consent",
    "ConsentEvent",
    "DataSource",
    "DataSourceStatus",
    "Device",
    "Domain",
    "EmployeeProfile",
    "Evaluation",
    "EvaluationMethod",
    "EvaluationRecord",
    "EvaluationStatus",
    "Evidence",
    "GapBasis",
    "GapLifecycle",
    "GapPriority",
    "KpiSnapshot",
    "MarketRequirement",
    "Notification",
    "Organization",
    "Program",
    "ProposalOrigin",
    "ProposalStatus",
    "RateLimitCounter",
    "RefreshToken",
    "Remediation",
    "RemediationStatus",
    "Role",
    "RoleSource",
    "Skill",
    "SkillChangeCause",
    "SkillEstimate",
    "SkillEstimateHistory",
    "SkillGap",
    "SkillSource",
    "StepEvidence",
    "TechSignal",
    "TrainingFormat",
    "TrainingProgress",
    "TrainingRequest",
    "TrainingRequestStatus",
    "TutorTurn",
    "User",
    "WebProvider",
    "WebSearchRun",
    "WebSearchStatus",
]
