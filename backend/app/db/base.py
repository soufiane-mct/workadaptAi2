"""Base déclarative, conventions de nommage et types partagés."""

import uuid
from datetime import datetime
from enum import Enum as PyEnum
from typing import Any

from sqlalchemy import JSON, DateTime, ForeignKey, MetaData, Uuid, func
from sqlalchemy import Enum as SAEnum
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

# Noms stables : les migrations Alembic restent lisibles et rejouables.
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}

# JSONB sur PostgreSQL, JSON ailleurs (tests éventuels sur SQLite).
JSONType = JSON().with_variant(JSONB(), "postgresql")


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class UUIDPrimaryKeyMixin:
    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )


def _organisation_courante_obligatoire() -> uuid.UUID:
    """Organisation portée par une ligne créée dans le contexte courant.

    La valeur est résolue **au moment de l'écriture**, pas à la
    déclaration du modèle : une ligne créée hors de tout contexte
    cloisonné échoue au lieu d'être enregistrée sans organisation.
    """
    from app.core.tenant import exiger_organization

    return exiger_organization()


class TenantMixin:
    """Rattache une ligne à l'entreprise qui la possède.

    La colonne `organization_id` est **non nulle** et **référencée** :
    une ligne sans organisation n'existe pas, et une organisation
    fantôme ne peut pas être inventée.

    Le filtre global de `app.core.tenant` recognise les tables
    cloisonnées par la présence de cette colonne : un modèle qui l'ajoute
    devient automatiquement cloisonné, sans déclaration supplémentaire.
    """

    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        default=_organisation_courante_obligatoire,
    )


JsonObject = dict[str, Any]
JsonList = list[Any]


def enum_type(enum_cls: type[PyEnum], name: str, length: int = 32) -> SAEnum:
    """Énumération stockée en texte, avec contrainte CHECK explicite."""
    return SAEnum(
        enum_cls,
        name=name,
        native_enum=False,
        create_constraint=True,
        length=length,
        values_callable=lambda members: [member.value for member in members],
    )
