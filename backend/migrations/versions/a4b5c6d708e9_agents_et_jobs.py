"""Socle des agents : prompts, file de travail, exécutions et productions.

Cette révision crée les **quatre tables** du socle LLM :

- `agent_prompts` — la version d'un prompt et son empreinte. Un prompt
  utilisé est conservé : il faut pouvoir relire ce qui a produit une sortie ;
- `agent_jobs` — la file de travail. `dedup_key` rend la file idempotente ;
- `agent_runs` — une exécution, avec le modèle **réellement** utilisé, la
  version et l'empreinte du prompt, les empreintes d'entrée et de sortie,
  les tokens, le coût et la latence ;
- `agent_artifacts` — ce qu'un agent a produit, **après** validation par le
  schéma.

La révision est **additive et non destructive** : aucune table existante
n'est modifiée, aucune donnée n'est supprimée, aucun secret n'est stocké.

Note sur les clés étrangères : `agent_jobs.run_id` et `agent_runs.job_id`
se référencent mutuellement. La contrainte est donc créée **après** les
deux tables, via `op.create_foreign_key`, faute de quoi PostgreSQL refuserait
la création.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "a4b5c6d708e9"
down_revision = "f3a4b5c6d708"
branch_labels = None
depends_on = None

#: Type JSON du projet : JSONB sur PostgreSQL, JSON ailleurs.
JSON_PROJET = sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")


def _statut_job() -> sa.Enum:
    """Type du statut d'un travail (texte + contrainte CHECK)."""
    return sa.Enum(
        "PENDING",
        "RUNNING",
        "SUCCEEDED",
        "FAILED",
        "CANCELLED",
        name="agent_job_status",
        native_enum=False,
        create_constraint=True,
        length=32,
    )


def _statut_run() -> sa.Enum:
    """Type du statut d'une exécution (texte + contrainte CHECK)."""
    return sa.Enum(
        "PENDING",
        "RUNNING",
        "SUCCEEDED",
        "REJECTED",
        "FAILED",
        name="agent_run_status",
        native_enum=False,
        create_constraint=True,
        length=32,
    )


def upgrade() -> None:
    op.create_table(
        "agent_prompts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("agent_name", sa.String(length=80), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("file_name", sa.String(length=160), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column(
            "activated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "agent_name",
            "version",
            name="uq_agent_prompts_name_version",
        ),
    )
    op.create_index("ix_agent_prompts_agent_name", "agent_prompts", ["agent_name"])
    op.create_index("ix_agent_prompts_sha256", "agent_prompts", ["sha256"])

    op.create_table(
        "agent_runs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("job_id", sa.Uuid(), nullable=True),
        sa.Column("agent_name", sa.String(length=80), nullable=False),
        sa.Column("model", sa.String(length=120), nullable=False),
        sa.Column("prompt_version", sa.Integer(), nullable=False),
        sa.Column("prompt_sha256", sa.String(length=64), nullable=False),
        sa.Column("input_sha256", sa.String(length=64), nullable=False),
        sa.Column("output_sha256", sa.String(length=64), nullable=True),
        sa.Column("tokens_in", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("tokens_out", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("cost_usd", sa.Float(), nullable=False, server_default="0"),
        sa.Column("latency_ms", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("status", _statut_run(), nullable=False),
        sa.Column("error_code", sa.String(length=60), nullable=True),
        sa.Column(
            "started_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_agent_runs_agent_name", "agent_runs", ["agent_name"])
    op.create_index("ix_agent_runs_model", "agent_runs", ["model"])
    op.create_index("ix_agent_runs_input_sha256", "agent_runs", ["input_sha256"])
    op.create_index("ix_agent_runs_status", "agent_runs", ["status"])
    op.create_index("ix_agent_runs_started_at", "agent_runs", ["started_at"])
    op.create_index("ix_agent_runs_job_id", "agent_runs", ["job_id"])

    op.create_table(
        "agent_jobs",
        sa.Column("id", sa.Uuid(), nullable=False),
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
        sa.Column("agent_name", sa.String(length=80), nullable=False),
        sa.Column("employee_id", sa.String(length=64), nullable=True),
        sa.Column("dedup_key", sa.String(length=64), nullable=False),
        sa.Column("payload", JSON_PROJET, nullable=False),
        sa.Column("status", _statut_job(), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "available_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("locked_by", sa.String(length=80), nullable=True),
        sa.Column("locked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("error_code", sa.String(length=60), nullable=True),
        sa.Column("run_id", sa.Uuid(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("dedup_key", name="uq_agent_jobs_dedup_key"),
    )
    op.create_index("ix_agent_jobs_agent_name", "agent_jobs", ["agent_name"])
    op.create_index("ix_agent_jobs_employee_id", "agent_jobs", ["employee_id"])
    op.create_index("ix_agent_jobs_available_at", "agent_jobs", ["available_at"])
    op.create_index(
        "ix_agent_jobs_status_available",
        "agent_jobs",
        ["status", "available_at"],
    )

    op.create_table(
        "agent_artifacts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("agent_name", sa.String(length=80), nullable=False),
        sa.Column("employee_id", sa.String(length=64), nullable=True),
        sa.Column("kind", sa.String(length=60), nullable=False),
        sa.Column("content", JSON_PROJET, nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["run_id"],
            ["agent_runs.id"],
            name=op.f("fk_agent_artifacts_run_id_agent_runs"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_agent_artifacts")),
    )
    op.create_index("ix_agent_artifacts_run_id", "agent_artifacts", ["run_id"])
    op.create_index("ix_agent_artifacts_agent_name", "agent_artifacts", ["agent_name"])
    op.create_index("ix_agent_artifacts_employee_id", "agent_artifacts", ["employee_id"])
    op.create_index("ix_agent_artifacts_kind", "agent_artifacts", ["kind"])
    op.create_index("ix_agent_artifacts_sha256", "agent_artifacts", ["sha256"])

    # Les deux références croisées ne peuvent pas être créées avec les
    # tables : chacune referme l'autre.
    op.create_foreign_key(
        "fk_agent_runs_job_id_agent_jobs",
        "agent_runs",
        "agent_jobs",
        ["job_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_foreign_key(
        "fk_agent_jobs_run_id_agent_runs",
        "agent_jobs",
        "agent_runs",
        ["run_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint(
        "fk_agent_jobs_run_id_agent_runs", "agent_jobs", type_="foreignkey"
    )
    op.drop_constraint(
        "fk_agent_runs_job_id_agent_jobs", "agent_runs", type_="foreignkey"
    )

    op.drop_index("ix_agent_artifacts_sha256", table_name="agent_artifacts")
    op.drop_index("ix_agent_artifacts_kind", table_name="agent_artifacts")
    op.drop_index("ix_agent_artifacts_employee_id", table_name="agent_artifacts")
    op.drop_index("ix_agent_artifacts_agent_name", table_name="agent_artifacts")
    op.drop_index("ix_agent_artifacts_run_id", table_name="agent_artifacts")
    op.drop_table("agent_artifacts")

    op.drop_index("ix_agent_jobs_status_available", table_name="agent_jobs")
    op.drop_index("ix_agent_jobs_available_at", table_name="agent_jobs")
    op.drop_index("ix_agent_jobs_employee_id", table_name="agent_jobs")
    op.drop_index("ix_agent_jobs_agent_name", table_name="agent_jobs")
    op.drop_table("agent_jobs")

    op.drop_index("ix_agent_runs_started_at", table_name="agent_runs")
    op.drop_index("ix_agent_runs_status", table_name="agent_runs")
    op.drop_index("ix_agent_runs_input_sha256", table_name="agent_runs")
    op.drop_index("ix_agent_runs_model", table_name="agent_runs")
    op.drop_index("ix_agent_runs_agent_name", table_name="agent_runs")
    op.drop_index("ix_agent_runs_job_id", table_name="agent_runs")
    op.drop_table("agent_runs")

    op.drop_index("ix_agent_prompts_sha256", table_name="agent_prompts")
    op.drop_index("ix_agent_prompts_agent_name", table_name="agent_prompts")
    op.drop_table("agent_prompts")
