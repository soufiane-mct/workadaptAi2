"""motif de refus du rôle

Un administrateur peut refuser l'inscription d'un compte. Le motif du refus est
conservé sur le compte : il est présenté à la personne concernée au moment de
sa connexion, puis retiré si le rôle est validé plus tard.

Revision ID: c6d7e8f90112
Revises: b5a2c3d4e506
Create Date: 2026-12-03 09:20:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c6d7e8f90112"
down_revision: str | None = "b5a2c3d4e506"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("users", sa.Column("role_rejection_reason", sa.String(length=400), nullable=True))


def downgrade() -> None:
    op.drop_column("users", "role_rejection_reason")
