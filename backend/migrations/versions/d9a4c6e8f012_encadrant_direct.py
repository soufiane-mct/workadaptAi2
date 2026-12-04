"""Encadrant direct des collaborateurs.

Cette révision est additive et compatible avec les données existantes :

- `users.manager_id` est une auto-référence **nullable** : un collaborateur a
  au plus un encadrant direct, et `NULL` signifie « pas d'encadrant affecté » ;
- la clé étrangère est `ON DELETE SET NULL` : retirer un compte encadrant ne
  supprime aucun collaborateur, il le laisse simplement sans encadrant ;
- aucune donnée existante n'est modifiée : la colonne est créée vide, et
  l'affectation se fait ensuite par l'administrateur, via l'API.

Aucun rôle n'est ajouté : `MANAGER` reste le rôle canonique de l'encadrement.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "d9a4c6e8f012"
down_revision = "b7d3e1f9a204"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("manager_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        op.f("fk_users_manager_id_users"),
        "users",
        "users",
        ["manager_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(op.f("ix_users_manager_id"), "users", ["manager_id"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_users_manager_id"), table_name="users")
    op.drop_constraint(op.f("fk_users_manager_id_users"), "users", type_="foreignkey")
    op.drop_column("users", "manager_id")
