"""Veille métier et tuteur conversationnel : deux tables additives.

Cette migration ouvre deux tables :

1. `market_requirements` — les **exigences professionnelles du marché**,
   établies sur des sources réelles et datées (registres publics, Brave,
   Tavily). La table est organisée par compétence : elle ne parle d'aucun
   collaborateur. C'est l'écart, qui est individuel, qui rapproche
   l'exigence du collaborateur.

2. `tutor_turns` — les tours de la **conversation réelle** du tuteur IA,
   afin qu'un collaborateur puisse reprendre sa formation exactement là où
   il l'avait laissée.

La migration est **additive et réversible** : aucune ligne existante n'est
modifiée, aucune colonne n'est supprimée, aucun type n'est modifié.

Usage :
    python -m alembic upgrade head
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "e2f3a4b567c8"
down_revision = "d1e2f3a4b567"
branch_labels = None
depends_on = None

#: Tables **cloisonnées** créées par cette migration.
#:
#: Les exigences du marché appartiennent à une entreprise : chaque
#: organisation tient son propre référentiel de marché. Les tours de
#: conversation du tuteur aussi : une conversation est celle d'un
#: collaborateur, dans son organisation.
TABLES_CLOISONNEES = [
    "market_requirements",
    "tutor_turns",
]

#: Tables **globales** créées par cette migration.
#:
#: Aucune : les deux tables sont des données d'entreprise.
TABLES_GLOBALES: list[str] = []


def upgrade() -> None:
    """Crée les deux tables de la veille métier et du tuteur."""
    op.add_column(
        "skill_gaps",
        sa.Column(
            "inference_market",
            sa.JSON().with_variant(postgresql.JSONB(), "postgresql"),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
            comment="Exigences du marché citées par l’inférence, avec leur portée",
        ),
    )
    op.create_table(
        "market_requirements",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "organization_id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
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
        sa.Column("skill_code", sa.String(length=64), nullable=False),
        sa.Column("competence_label", sa.String(length=160), nullable=False),
        sa.Column("exigence", sa.Text(), nullable=False),
        sa.Column(
            "nature",
            sa.String(length=20),
            server_default="EXIGENCE",
            nullable=False,
            comment="Nature de l'exigence : TECHNOLOGIE, CADRE, OUTIL, PRATIQUE, EXIGENCE",
        ),
        sa.Column(
            "importance",
            sa.String(length=20),
            server_default="IMPORTANTE",
            nullable=False,
            comment="Importance selon le marché : CRITIQUE, IMPORTANTE, EMERGENTE",
        ),
        sa.Column(
            "explicite",
            sa.Text(),
            server_default="",
            nullable=False,
            comment="Pourquoi cette exigence compte",
        ),
        sa.Column("source_url", sa.String(length=512), nullable=False),
        sa.Column("source_title", sa.String(length=255), server_default="", nullable=False),
        sa.Column(
            "source_date",
            sa.DateTime(timezone=True),
            nullable=True,
            comment="Date de publication de la source",
        ),
        sa.Column(
            "retrieved_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
            comment="Date de consultation de la source",
        ),
        sa.Column("provider", sa.String(length=32), server_default="REGISTRES", nullable=False),
        sa.Column(
            "model",
            sa.String(length=120),
            nullable=True,
            comment="Modèle réellement utilisé pour produire l'exigence",
        ),
        sa.Column(
            "agent_run_id",
            postgresql.UUID(as_uuid=True),
            nullable=True,
            comment="Exécution d'agent ayant produit l'exigence",
        ),
        sa.Column("exigence_hash", sa.String(length=64), nullable=False),
        sa.Column(
            "detected_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "importance IN ('CRITIQUE', 'IMPORTANTE', 'EMERGENTE')",
            name="market_importance",
        ),
        sa.CheckConstraint(
            "nature IN ('TECHNOLOGIE', 'CADRE', 'OUTIL', 'PRATIQUE', 'EXIGENCE')",
            name="market_nature",
        ),
        sa.ForeignKeyConstraint(
            ["agent_run_id"],
            ["agent_runs.id"],
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_market_requirements_organization_id",
        "market_requirements",
        ["organization_id"],
    )
    op.create_index(
        "ix_market_requirements_skill_code",
        "market_requirements",
        ["skill_code"],
    )
    op.create_index(
        "ix_market_requirements_source_url",
        "market_requirements",
        ["source_url"],
    )
    op.create_index(
        "ix_market_requirements_exigence_hash",
        "market_requirements",
        ["exigence_hash"],
    )
    op.create_index(
        "ix_market_requirements_agent_run_id",
        "market_requirements",
        ["agent_run_id"],
    )
    op.create_index(
        "uq_market_requirements_hash",
        "market_requirements",
        ["organization_id", "skill_code", "exigence_hash"],
        unique=True,
    )

    op.create_table(
        "tutor_turns",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "organization_id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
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
        sa.Column("request_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("employee_id", sa.String(length=64), nullable=False),
        sa.Column("unit_id", sa.String(length=128), nullable=False),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("role", sa.String(length=20), nullable=False),
        sa.Column("contenu", sa.Text(), nullable=False),
        sa.Column(
            "indices",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "exercice_supplementaire",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
            comment="Exercice supplémentaire proposé par le tuteur",
        ),
        sa.Column(
            "comprehension",
            sa.String(length=20),
            nullable=True,
            comment="Signal de compréhension produit par le tuteur (jamais un niveau)",
        ),
        sa.Column(
            "agent_run_id",
            postgresql.UUID(as_uuid=True),
            nullable=True,
            comment="Exécution d'agent ayant produit ce tour",
        ),
        sa.CheckConstraint("role IN ('COLLABORATEUR', 'TUTEUR')", name="tutor_turn_role"),
        sa.ForeignKeyConstraint(
            ["agent_run_id"],
            ["agent_runs.id"],
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["request_id"],
            ["training_requests.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_tutor_turns_organization_id",
        "tutor_turns",
        ["organization_id"],
    )
    op.create_index(
        "ix_tutor_turns_request_id",
        "tutor_turns",
        ["request_id"],
    )
    op.create_index(
        "ix_tutor_turns_employee_id",
        "tutor_turns",
        ["employee_id"],
    )
    op.create_index(
        "ix_tutor_turns_agent_run_id",
        "tutor_turns",
        ["agent_run_id"],
    )
    op.create_index(
        "ix_tutor_turns_request_unit",
        "tutor_turns",
        ["request_id", "unit_id"],
    )
    op.create_index(
        "uq_tutor_turns_request_unit_sequence",
        "tutor_turns",
        ["request_id", "unit_id", "sequence"],
        unique=True,
    )


def downgrade() -> None:
    """Retire les deux tables.

    Le retour arrière efface les exigences de marché et les tours de
    conversation : ce sont des productions d'agents, pas des données de
    gestion. Le comportement attendu d'un retour au schéma précédent.
    """
    op.drop_index("uq_tutor_turns_request_unit_sequence", table_name="tutor_turns")
    op.drop_index("ix_tutor_turns_request_unit", table_name="tutor_turns")
    op.drop_index("ix_tutor_turns_agent_run_id", table_name="tutor_turns")
    op.drop_index("ix_tutor_turns_employee_id", table_name="tutor_turns")
    op.drop_index("ix_tutor_turns_request_id", table_name="tutor_turns")
    op.drop_index("ix_tutor_turns_organization_id", table_name="tutor_turns")
    op.drop_table("tutor_turns")

    op.drop_index("uq_market_requirements_hash", table_name="market_requirements")
    op.drop_index("ix_market_requirements_agent_run_id", table_name="market_requirements")
    op.drop_index("ix_market_requirements_exigence_hash", table_name="market_requirements")
    op.drop_index("ix_market_requirements_source_url", table_name="market_requirements")
    op.drop_index("ix_market_requirements_skill_code", table_name="market_requirements")
    op.drop_index("ix_market_requirements_organization_id", table_name="market_requirements")
    op.drop_table("market_requirements")
    op.drop_column("skill_gaps", "inference_market")
