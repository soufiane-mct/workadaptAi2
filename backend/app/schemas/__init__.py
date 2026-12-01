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

__all__ = [
    "CollectionEventOut",
    "CollectionRunOut",
    "CollectorEvent",
    "ConsentOut",
    "ConsentUpdate",
    "DataSourceOut",
    "DeviceOut",
    "DeviceRegistration",
    "DeviceWithToken",
    "GapOut",
    "IngestionBatch",
    "IngestionReportOut",
    "LoginInput",
    "LogoutInput",
    "ProfileOut",
    "ProfileUpdate",
    "RefreshInput",
    "RegisterInput",
    "SkillOut",
    "SkillsOverview",
    "TokenPair",
    "UserOut",
]
