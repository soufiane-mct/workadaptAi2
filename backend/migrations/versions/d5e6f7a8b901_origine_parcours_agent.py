"""Origine d'un parcours : règle du serveur, ou composition par un agent.

Le parcours d'une formation porte désormais deux informations de plus :

- `origin` — la parcours a été écrit par les **règles du serveur**
  (`DETERMINISTE`) ou **composé** par un agent puis validé par le serveur
  (`AGENT`). Cette valeur est décidée par le serveur : elle n'est jamais
  recopiée depuis la sortie du modèle ;
- `generator_run_id` — l'exécution d'agent qui a produit le parcours. Elle
  est **effacée** si la trace d'exécution disparaît : le parcours, lui,
  reste parfaitement valide.

Pourquoi cette traçabilité est nécessaire : un curriculum « généré » doit
être distinguable d'un curriculum déterministe **par la donnée elle-même**,
pas par une promesse d'interface. Le collaborateur, et le superviseur qui
approuve, doivent pouvoir savoir d'où vient le parcours qu'ils lisent.

La migration est **additive et réversible** : elle ajoute deux colonnes,
sans rien effacer ni réécrire. La valeur par défaut est `DETERMINISTE` :
tous les parcours existants restent, à juste titre, des parcours de règles.

Usage :
    python -m alembic upgrade head
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "d5e6f7a8b901"
down_revision = "c4d5e6f70812"
branch_labels = None
depends_on = None

#: Valeurs acceptées pour l'origine d'un parcours.
VALEURS_ORIGINE = ("DETERMINISTE", "AGENT")


def upgrade() -> None:
    """Ajoute `origin` et `generator_run_id` à la table `programs`.

    `origin` est non nulle et vaut `DETERMINISTE` par défaut : un parcours
    créé sans mention explicite est un parcours de règles, comme avant.
    """
    op.add_column(
        "programs",
        sa.Column(
            "origin",
            sa.Enum(
                *VALEURS_ORIGINE,
                name="program_origin",
                native_enum=False,
                create_constraint=True,
                length=32,
            ),
            server_default="DETERMINISTE",
            nullable=False,
            comment="Origine du parcours : règles du serveur ou composition par un agent",
        ),
    )
    op.add_column(
        "programs",
        sa.Column(
            "generator_run_id",
            sa.Uuid(),
            nullable=True,
            comment="Exécution d'agent ayant composé le parcours",
        ),
    )
    op.create_foreign_key(
        "fk_programs_generator_run_id",
        "programs",
        "agent_runs",
        ["generator_run_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(
        "ix_programs_generator_run_id",
        "programs",
        ["generator_run_id"],
        unique=False,
    )


def downgrade() -> None:
    """Retire les deux colonnes et la clé étrangère.

    Le retrait est destructif pour l'information qu'elles portent : les
    parcours composés par un agent redeviennent, en base, des parcours
    déterministes. C'est le comportement attendu d'un retour arrière — le
    serveur redevient cohérent avec le schéma précédent.
    """
    op.drop_index("ix_programs_generator_run_id", table_name="programs")
    op.drop_constraint(
        "fk_programs_generator_run_id", "programs", type_="foreignkey"
    )
    op.drop_column("programs", "generator_run_id")
    op.drop_column("programs", "origin")
