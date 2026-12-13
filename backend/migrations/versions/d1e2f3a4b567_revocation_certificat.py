"""Révocation de certificat : deux colonnes additives.

Un certificat délivré ne se supprime pas : il se **révoque**. La ligne
reste, la date et le motif sont conservés, et la vérification par numéro
de série distingue alors `VALIDE`, `REVOQUE` et `INCONNU`.

La migration est **additive et réversible** : aucune ligne n'est modifiée
pour les certificats existants (`revoked_at` reste `NULL`, ce qui signifie
« valide »).

Usage :
    python -m alembic upgrade head
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "d1e2f3a4b567"
down_revision = "c0d1e2f3a456"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Ajoute la date et le motif de révocation aux certificats."""
    op.add_column(
        "certificates",
        sa.Column(
            "revoked_at",
            sa.DateTime(timezone=True),
            nullable=True,
            comment="Revocation du certificat (NULL = valide)",
        ),
    )
    op.add_column(
        "certificates",
        sa.Column(
            "revoked_reason",
            sa.String(length=255),
            nullable=True,
            comment="Motif de revocation, sans donnee personnelle",
        ),
    )


def downgrade() -> None:
    """Retire les colonnes de révocation.

    Le retour arrière efface les révocations : les certificats révoqués
    redeviennent valides. C'est le comportement attendu d'un retour au
    schéma précédent, qui ne connaissait pas la révocation.
    """
    op.drop_column("certificates", "revoked_reason")
    op.drop_column("certificates", "revoked_at")
