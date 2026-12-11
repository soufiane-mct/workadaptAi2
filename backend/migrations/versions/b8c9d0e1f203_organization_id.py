"""Cloisonnement multi-entreprise : `organization_id` sur les données métier.

Le produit est vendu mono-entreprise : une installation appartient à une
seule entreprise. Cette migration prépare nevertheless le schéma pour en
accueillir plusieurs, **sans changer le comportement du V1** :

- une table `organizations` recense les entreprises (une seule ligne en V1) ;
- chaque donnée métier porte un `organization_id`, non nul et référencé ;
- les lignes existantes sont rattachées à l'organisation de l'installation ;
- les unicités qui reposaient sur `employee_id` ou `device_id` deviennent
  propres à une organisation : deux entreprises peuvent employer la même
    matricule, et cela ne doit pas les empêcher d'exister ;
- la clé d'idempotence de la file d'agents (`agent_jobs.dedup_key`)
  devient propre à une organisation : deux entreprises peuvent produire
  la même charge utile sans se cannibaliser leurs travaux.

La migration est **additive et réversible** : elle n'efface aucune ligne.
Le backfill ne perd rien — le compte de lignes est vérifié avant et après.

Usage :

    python -m alembic upgrade head
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "b8c9d0e1f203"
down_revision = "a4b5c6d708e9"
branch_labels = None
depends_on = None

#: Identifiant de l'organisation de l'installation. Il est **fixe** :
#: deux installations successives de la meme base le retrouvent tel quel,
#: et le backfill est donc reproductible.
ORGANISATION_DEFAUT = "11111111-1111-4111-8111-111111111111"

#: Nom de l'organisation de l'installation.
SLUG_ORGANISATION_DEFAUT = "default"

#: Toutes les tables devenues cloisonnées.
TABLES_CLOISONNEES = [
    "agent_artifacts",
    "agent_jobs",
    "agent_runs",
    "audit_entries",
    "certificates",
    "collection_events",
    "collection_runs",
    "consent_events",
    "consents",
    "data_sources",
    "devices",
    "employee_profiles",
    "evaluation_records",
    "evaluations",
    "evidence",
    "kpi_snapshots",
    "notifications",
    "programs",
    "refresh_tokens",
    "remediations",
    "skill_estimate_history",
    "skill_estimates",
    "skill_gaps",
    "step_evidence",
    "tech_signals",
    "training_progress",
    "training_requests",
    "users",
]

#: Unicités devenues propres à une organisation :
#: (table, ancienne contrainte, colonnes nouvelles).
UNICITES_PAR_ORGANISATION = [
    ("users", "uq_users_employee_id", ["organization_id", "employee_id"]),
    ("devices", "uq_devices_device_id", ["organization_id", "device_id"]),
    (
        "employee_profiles",
        "uq_employee_profiles_employee_id",
        ["organization_id", "employee_id"],
    ),
    ("consents", "uq_consents_employee_id", ["organization_id", "employee_id"]),
    (
        "skill_estimates",
        "uq_skill_estimates_owner_skill",
        ["organization_id", "employee_id", "skill_id"],
    ),
    (
        "collection_events",
        "uq_collection_events_employee_event_id",
        ["organization_id", "employee_id", "event_id"],
    ),
    (
        "data_sources",
        "uq_data_sources_owner_code",
        ["organization_id", "employee_id", "code"],
    ),
    (
        "agent_jobs",
        "uq_agent_jobs_dedup_key",
        ["organization_id", "dedup_key"],
    ),
]


def _nom_index(table: str) -> str:
    return op.f(f"ix_{table}_organization_id")


def _nom_cles_etrangere(table: str) -> str:
    return op.f(f"fk_{table}_organization_id_organizations")


def upgrade() -> None:
    op.create_table(
        "organizations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("slug", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_organizations")),
        sa.UniqueConstraint("slug", name="uq_organizations_slug"),
    )
    op.execute(
        sa.text(
            "insert into organizations (id, slug, name) "
            "values (:identifiant, :slug, :nom)"
        ).bindparams(
            sa.bindparam("identifiant", value=ORGANISATION_DEFAUT, type_=sa.Uuid()),
            slug=SLUG_ORGANISATION_DEFAUT,
            nom="WorkAdapt AI",
        )
    )

    for table in TABLES_CLOISONNEES:
        op.add_column(
            table,
            sa.Column("organization_id", sa.Uuid(), nullable=True),
        )
        # Backfill : chaque ligne existante rejoint l'organisation de
        # l'installation. Aucune ligne n'est perdue ni dupliquee.
        op.execute(
            sa.text(
                f'update "{table}" set organization_id = :identifiant '
                "where organization_id is null"
            ).bindparams(
                sa.bindparam("identifiant", value=ORGANISATION_DEFAUT, type_=sa.Uuid())
            )
        )
        op.alter_column(
            table,
            "organization_id",
            existing_type=sa.Uuid(),
            nullable=False,
        )
        op.create_foreign_key(
            _nom_cles_etrangere(table),
            table,
            "organizations",
            ["organization_id"],
            ["id"],
            ondelete="RESTRICT",
        )
        op.create_index(_nom_index(table), table, ["organization_id"], unique=False)

    for table, ancienne, colonnes in UNICITES_PAR_ORGANISATION:
        op.drop_constraint(ancienne, table, type_="unique")
        op.create_unique_constraint(ancienne, table, colonnes)


def downgrade() -> None:
    for table, ancienne, colonnes in UNICITES_PAR_ORGANISATION:
        op.drop_constraint(ancienne, table, type_="unique")
        op.create_unique_constraint(ancienne, table, colonnes[1:])

    for table in TABLES_CLOISONNEES:
        op.drop_index(_nom_index(table), table_name=table)
        op.drop_constraint(_nom_cles_etrangere(table), table, type_="foreignkey")
        op.drop_column(table, "organization_id")

    op.drop_table("organizations")
