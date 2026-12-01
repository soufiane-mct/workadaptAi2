"""origine du rôle et validation administrateur

Le serveur devient l'autorité du rôle : chaque compte porte désormais la
source de son rôle (`SELF` pour une inscription autonome, `DEMO` pour un compte
provisionné par la plateforme, `ADMIN` pour un rôle validé par un
administrateur) et la date de cette validation.

Les comptes existants sont alignés sur `DEMO` par la valeur par défaut de la
colonne ; l'application les recharge ensuite avec leur date de validation.

Revision ID: 5d656a672c43
Revises: a7207b9b7b7e
Create Date: 2026-11-30 12:57:56.830789

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "5d656a672c43"
down_revision: str | None = "a7207b9b7b7e"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column(
            "role_source",
            sa.Enum(
                "SELF",
                "DEMO",
                "ADMIN",
                name="user_role_source",
                native_enum=False,
                create_constraint=True,
                length=32,
            ),
            server_default="DEMO",
            nullable=False,
        ),
    )
    op.add_column(
        "users", sa.Column("role_validated_at", sa.DateTime(timezone=True), nullable=True)
    )


def downgrade() -> None:
    op.drop_column("users", "role_validated_at")
    op.drop_column("users", "role_source")
