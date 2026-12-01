"""Contrats d'API (Pydantic) exposes au frontend."""

from app.schemas.auth import (
    LoginInput,
    LogoutInput,
    RefreshInput,
    RegisterInput,
    TokenPair,
    UserOut,
)

__all__ = [
    "LoginInput",
    "LogoutInput",
    "RefreshInput",
    "RegisterInput",
    "TokenPair",
    "UserOut",
]
