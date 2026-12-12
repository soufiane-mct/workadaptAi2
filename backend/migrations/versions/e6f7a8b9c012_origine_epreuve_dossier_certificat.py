"""Origine d'une épreuve et dossier de certification.

L'épreuve porte désormais deux informations de plus :

- `origin` — l'épreuve a été construite par les **règles du serveur**
  (`DETERMINISTE`) ou ses mises en situation et ses corrigés ont été
  **composés** par un agent puis validés par le serveur (`AGENT`). Cette
  valeur est décidée par le serveur : elle n'est jamais recopiée depuis la
  sortie du modèle ;
- `generator_run_id` — l'exécution d'agent qui a composé l'épreuve. Elle
  est **effacée** si la trace d'exécution disparaît : l'épreuve, elle,
  reste parfaitement valable.

Le certificat porte de son côté un `dossier` : la rédaction du dossier de
certification, produite par l'agent **après** la délivrance. Le dossier ne
contient aucune donnée de délivrance — le numéro de série et l'horodatage
restent des colonnes du certificat, produites par le serveur.

Pourquoi cette traçabilité est nécessaire : une épreuve « composée par
une IA » doit être distinguable d'une épreuve déterministe **par la donnée
elle-même**, pas par une promesse d'interface. Le collaborateur doit
pouvoir savoir d'où vient ce qu'il lit.

La migration est **additive et réversible** : elle ajoute trois colonnes,
sans rien effacer ni réécrire. La valeur par défaut est `DETERMINISTE` :
toutes les épreuves existantes restent, à juste titre, des épreuves de
règles.

Usage :
    python -m alembic upgrade head
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "e6f7a8b9c012"
down_revision = "d5e6f7a8b901"
branch_labels = None
depends_on = None

#: Valeurs acceptées pour l'origine d'une épreuve.
VALEURS_ORIGINE = ("DETERMINISTE", "AGENT")


def upgrade() -> None:
    """Ajoute `origin` et `generator_run_id` aux épreuves, `dossier` aux certificats."""
    op.add_column(
        "evaluations",
        sa.Column(
            "origin",
            sa.Enum(
                *VALEURS_ORIGINE,
                name="evaluation_origin",
                native_enum=False,
                create_constraint=True,
                length=32,
            ),
            server_default="DETERMINISTE",
            nullable=False,
            comment="Origine de l'épreuve : règles du serveur ou composition par un agent",
        ),
    )
    op.add_column(
        "evaluations",
        sa.Column(
            "generator_run_id",
            sa.Uuid(),
            nullable=True,
            comment="Exécution d'agent ayant composé l'épreuve",
        ),
    )
    op.create_foreign_key(
        "fk_evaluations_generator_run_id",
        "evaluations",
        "agent_runs",
        ["generator_run_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(
        "ix_evaluations_generator_run_id",
        "evaluations",
        ["generator_run_id"],
        unique=False,
    )
    op.add_column(
        "certificates",
        sa.Column(
            "dossier",
            sa.JSON().with_variant(postgresql.JSONB(), "postgresql"),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
            comment="Dossier de certification rédigé après la délivrance",
        ),
    )


def downgrade() -> None:
    """Retire les trois colonnes et la clé étrangère.

    Le retrait est destructif pour l'information qu'elles portent : les
    épreuves composées par un agent redeviennent, en base, des épreuves
    déterministes, et les dossiers de certification disparaissent. C'est le
    comportement attendu d'un retour arrière — le serveur redevient cohérent
    avec le schéma précédent.
    """
    op.drop_column("certificates", "dossier")
    op.drop_index("ix_evaluations_generator_run_id", table_name="evaluations")
    op.drop_constraint(
        "fk_evaluations_generator_run_id", "evaluations", type_="foreignkey"
    )
    op.drop_column("evaluations", "generator_run_id")
    op.drop_column("evaluations", "origin")
