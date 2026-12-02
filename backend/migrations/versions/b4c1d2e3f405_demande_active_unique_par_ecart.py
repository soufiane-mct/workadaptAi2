"""demande active unique par ecart

Un écart peut porter plusieurs demandes de formation successives : une
nouvelle tentative après un rejet, une remédiation après un échec
d'évaluation. L'unicité stricte sur `gap_id` l'interdisait.

La contrainte est remplacée par un index unique partiel : un écart porte au
plus une demande active (`PENDING`, `APPROVED`, `CHANGES_REQUESTED`,
`IN_PROGRESS`). Les demandes closes (`REJECTED`, `CANCELLED`, `COMPLETED`)
restent conservées et lisibles.

Revision ID: b4c1d2e3f405
Revises: 5d656a672c43
Create Date: 2026-12-02 10:20:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b4c1d2e3f405"
down_revision: str | None = "5d656a672c43"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


ACTIVE = "status IN ('PENDING', 'APPROVED', 'CHANGES_REQUESTED', 'IN_PROGRESS')"


def upgrade() -> None:
    op.drop_constraint("uq_training_requests_gap_id", "training_requests", type_="unique")
    op.create_index(
        "uq_training_requests_gap_id_active",
        "training_requests",
        ["gap_id"],
        unique=True,
        postgresql_where=sa.text(ACTIVE),
    )


def downgrade() -> None:
    op.drop_index("uq_training_requests_gap_id_active", table_name="training_requests")
    op.create_unique_constraint("uq_training_requests_gap_id", "training_requests", ["gap_id"])
