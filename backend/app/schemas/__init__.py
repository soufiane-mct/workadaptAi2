"""Contrats d'API (Pydantic) exposés au frontend."""

from app.schemas.auth import (
    LoginInput,
    LogoutInput,
    RefreshInput,
    RegisterInput,
    TokenPair,
    UserOut,
)
from app.schemas.collection import (
    CollectionEventOut,
    CollectionRunOut,
    CollectorEvent,
    DataSourceOut,
    DeviceOut,
    DeviceRegistration,
    DeviceWithToken,
    IngestionBatch,
    IngestionReportOut,
)
from app.schemas.profile import ConsentOut, ConsentUpdate, ProfileOut, ProfileUpdate
from app.schemas.skills import GapOut, SkillOut, SkillsOverview
from app.schemas.training import (
    CapstoneIn,
    EvidenceItemIn,
    ProgramOut,
    StepEvidenceIn,
    StepEvidenceOut,
    TrainingDecisionIn,
    TrainingProgressOut,
    TrainingRequestIn,
    TrainingRequestOut,
)

__all__ = [
    "CapstoneIn",
    "CollectionEventOut",
    "CollectionRunOut",
    "CollectorEvent",
    "ConsentOut",
    "ConsentUpdate",
    "DataSourceOut",
    "DeviceOut",
    "DeviceRegistration",
    "DeviceWithToken",
    "EvidenceItemIn",
    "GapOut",
    "IngestionBatch",
    "IngestionReportOut",
    "LoginInput",
    "LogoutInput",
    "ProfileOut",
    "ProfileUpdate",
    "ProgramOut",
    "RefreshInput",
    "RegisterInput",
    "SkillOut",
    "SkillsOverview",
    "StepEvidenceIn",
    "StepEvidenceOut",
    "TokenPair",
    "TrainingDecisionIn",
    "TrainingProgressOut",
    "TrainingRequestIn",
    "TrainingRequestOut",
    "UserOut",
]
