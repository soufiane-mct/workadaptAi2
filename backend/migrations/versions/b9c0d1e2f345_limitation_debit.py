"""Limitation de débit : compteurs durables, par adresse IP et par utilisateur.

Le lot T9 ajoute une table :

- `rate_limit_counters` — le **compteur** de chaque périmètre et de chaque
  fenêtre. Elle est **globale**, et c'est délibéré : une limitation par
  adresse IP doit s'appliquer **avant** toute session, donc aux
  tentatives de connexion, quand aucune organisation n'est encore connue.
  Un compteur rattaché à une entreprise ne pourrait pas faire son travail.

La table ne porte **aucune donnée personnelle** : une empreinte de
l'adresse IP calculée avec une clé secrète du serveur, le nom du
périmètre, l'ouverture de la fenêtre et un compteur. Ni nom, ni matricule,
ni contenu, ni adresse IP en clair.

La migration est **additive et réversible** : rien n'est effacé, rien
n'est réécrit. Les compteurs éventuels disparaissent au retour arrière —
c'est le comportement attendu, un limiteur qui repart de zéro est sans
danger.

Usage :
    python -m alembic upgrade head
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "b9c0d1e2f345"
down_revision = "a8b9c0d1e234"
branch_labels = None
depends_on = None

#: Table **globale** créée par cette migration.
TABLES_GLOBALES = [
    "rate_limit_counters",
]


def upgrade() -> None:
    """Crée la table des compteurs de limitation de débit."""
    op.create_table(
        "rate_limit_counters",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "scope",
            sa.String(length=40),
            nullable=False,
            comment="Perimetre compte : ip, ip_auth, user ou user_day",
        ),
        sa.Column(
            "key_hash",
            sa.String(length=64),
            nullable=False,
            comment="Empreinte de la cle comptee (adresse IP ou compte)",
        ),
        sa.Column(
            "window_started_at",
            sa.DateTime(timezone=True),
            nullable=False,
            comment="Ouverture de la fenetre de comptage",
        ),
        sa.Column(
            "count",
            sa.Integer(),
            nullable=False,
            server_default="0",
            comment="Nombre d'appels observes dans la fenetre",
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
        sa.PrimaryKeyConstraint("id", name=op.f("pk_rate_limit_counters")),
        sa.UniqueConstraint(
            "scope",
            "key_hash",
            "window_started_at",
            name="uq_rate_limit_counters_scope_key_window",
        ),
    )
    op.create_index("ix_rate_limit_counters_scope", "rate_limit_counters", ["scope"])
    op.create_index("ix_rate_limit_counters_key_hash", "rate_limit_counters", ["key_hash"])
    op.create_index(
        "ix_rate_limit_counters_window_started_at",
        "rate_limit_counters",
        ["window_started_at"],
    )


def downgrade() -> None:
    """Supprime la table des compteurs de limitation de débit."""
    op.drop_index(
        "ix_rate_limit_counters_window_started_at",
        table_name="rate_limit_counters",
    )
    op.drop_index("ix_rate_limit_counters_key_hash", table_name="rate_limit_counters")
    op.drop_index("ix_rate_limit_counters_scope", table_name="rate_limit_counters")
    op.drop_table("rate_limit_counters")
