"""Recalcul de la priorité des écarts et datation du recalcul.

Cette révision est additive et **non destructive** :

- `skill_gaps.priority_updated_at` date le dernier recalcul de la priorité
  d'un écart. La colonne est initialisée à la date du jour : aucune
  priorité n'est inventée, la date dit simplement « lu et recalculé à ce
  moment-là » ;
- les priorités **figées** depuis la création des écarts sont corrigées
  d'après le déficit réel que PostgreSQL calcule déjà dans la colonne
  générée `gap`. Seules des valeurs dérivées sont réécrites : aucun niveau,
  aucune cible, aucune preuve, aucune donnée personnelle n'est touché.

Rappel de la règle : la priorité est une valeur dérivée du déficit
(`>= 30` → haute, `>= 15` → moyenne, sinon basse). Elle est désormais
recalculée à chaque progression du niveau, et datée.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "f3a4b5c6d708"
down_revision = "e2f3a4b5c607"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "skill_gaps",
        sa.Column(
            "priority_updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )

    # Les priorités écrites à la création des écarts ne suivaient pas les
    # progressions de niveau. Elles sont recalculées d'après le déficit
    # courant — la colonne `gap`, calculée par PostgreSQL — et datées.
    op.execute(
        """
        UPDATE skill_gaps
        SET priority = CASE
                WHEN gap >= 30 THEN 'HIGH'
                WHEN gap >= 15 THEN 'MEDIUM'
                ELSE 'LOW'
            END,
            priority_updated_at = now()
        """
    )


def downgrade() -> None:
    op.drop_column("skill_gaps", "priority_updated_at")
