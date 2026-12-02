"""suivi evaluation et certificat de la demande

La demande de formation porte désormais l'épreuve qui lui est rattachée et le
certificat qui a été délivré. `certificate_id` non nul ferme la boucle : plus
aucune évaluation n'est ouverte sur cette formation.

Revision ID: b5a2c3d4e506
Revises: b4c1d2e3f405
Create Date: 2026-12-02 16:10:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b5a2c3d4e506"
down_revision: str | None = "b4c1d2e3f405"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "training_requests",
        sa.Column("evaluation_id", sa.Uuid(), nullable=True),
    )
    op.create_index(
        "ix_training_requests_evaluation_id",
        "training_requests",
        ["evaluation_id"],
        unique=False,
    )
    op.create_foreign_key(
        "fk_training_requests_evaluation_id_evaluations",
        "training_requests",
        "evaluations",
        ["evaluation_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.add_column(
        "training_requests",
        sa.Column("certificate_id", sa.Uuid(), nullable=True),
    )
    op.create_index(
        "ix_training_requests_certificate_id",
        "training_requests",
        ["certificate_id"],
        unique=False,
    )
    op.create_foreign_key(
        "fk_training_requests_certificate_id_certificates",
        "training_requests",
        "certificates",
        ["certificate_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint(
        "fk_training_requests_certificate_id_certificates",
        "training_requests",
        type_="foreignkey",
    )
    op.drop_index("ix_training_requests_certificate_id", table_name="training_requests")
    op.drop_column("training_requests", "certificate_id")
    op.drop_constraint(
        "fk_training_requests_evaluation_id_evaluations",
        "training_requests",
        type_="foreignkey",
    )
    op.drop_index("ix_training_requests_evaluation_id", table_name="training_requests")
    op.drop_column("training_requests", "evaluation_id")
