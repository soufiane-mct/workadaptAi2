"""Collecteur ActivityWatch : état de collecte par collaborateur.

Cette migration crée une seule table additive, `collector_states` : l'état
du collecteur local ActivityWatch pour chaque collaborateur (actif ou non,
horodatages de démarrage, d'arrêt et de synchronisation, dernière erreur).
Elle ne contient aucun relevé brut et aucun jeton de synchronisation.

Aucune table existante n'est modifiée, aucune ligne n'est supprimée : la
migration est **additive et réversible**.

Usage :
    python -m alembic upgrade head
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "c3d4e5f6a708"
down_revision = "b2c3d4e5f607"
branch_labels = None
depends_on = None

#: Tables **cloisonnées** créées par cette migration.
#:
#: L'état du collecteur appartient à l'entreprise du collaborateur : il est
#: cloisonné comme les autres données métier.
TABLES_CLOISONNEES = [
    "collector_states",
]

#: Tables **globales** créées par cette migration.
TABLES_GLOBALES: list[str] = []


def upgrade() -> None:
    """Crée la table d'état du collecteur ActivityWatch."""
    op.create_table(
        "collector_states",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "organization_id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("employee_id", sa.String(length=64), nullable=False),
        sa.Column(
            "active",
            sa.Boolean(),
            server_default=sa.false(),
            nullable=False,
            comment="Collecte ActivityWatch démarrée par le collaborateur",
        ),
        sa.Column("device_id", sa.String(length=128), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("stopped_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_attempt_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_sync_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "last_error",
            sa.Text(),
            nullable=True,
            comment="Dernière erreur de synchronisation, jamais un relevé brut",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "organization_id",
            "employee_id",
            name="uq_collector_states_employee",
        ),
    )
    op.create_index(
        "ix_collector_states_organization_id",
        "collector_states",
        ["organization_id"],
    )
    op.create_index(
        "ix_collector_states_employee_id",
        "collector_states",
        ["employee_id"],
    )


def downgrade() -> None:
    """Retire la table d'état du collecteur."""
    op.drop_index("ix_collector_states_employee_id", table_name="collector_states")
    op.drop_index("ix_collector_states_organization_id", table_name="collector_states")
    op.drop_table("collector_states")
