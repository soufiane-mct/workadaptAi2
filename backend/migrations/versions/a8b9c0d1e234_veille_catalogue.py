"""Veille technologique : catalogue versionné, propositions et recherches web.

Le lot T8 ajoute trois tables et une colonne :

- `catalogue_versions` — l'**historique** du catalogue des outils. Chaque
  version porte son contenu, son empreinte SHA-256, son origine et sa date.
  Elle est **globale**, comme la table `skills` : le catalogue est une
  référence du produit, pas une donnée d'entreprise ;
- `catalogue_proposals` — les propositions d'outils à revoir. Elles sont
  **cloisonnées** : une entreprise voit ses propositions, pas celles des
  autres. Une proposition n'est jamais publiée par l'agent : elle attend
  une décision humaine ;
- `web_search_runs` — le **journal** des recherches web. Il est
  cloisonné, et c'est lui qui porte le décompte du budget de requêtes ;
- `skill_gaps.catalogue_version` — la version du catalogue **citée** par
  l'analyse qui a produit l'inférence.

La migration est **additive et réversible** : rien n'est effacé, rien
n'est réécrit. Les écarts existants gardent une version de catalogue
nulle, ce qui est exact : ils ont été analysés avant que le catalogue ne
soit versionné.

Usage :
    python -m alembic upgrade head
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "a8b9c0d1e234"
down_revision = "f7a8b9c0d123"
branch_labels = None
depends_on = None

#: Valeurs acceptées pour l'état d'une proposition.
VALEURS_STATUT = ("PENDING", "APPROVED", "REJECTED", "CHANGES_REQUESTED")

#: Valeurs acceptées pour l'origine d'une proposition.
VALEURS_ORIGINE = ("SIGNAL_LOCAL", "WEB")

#: Valeurs acceptées pour un fournisseur de recherche.
VALEURS_FOURNISSEUR = ("BRAVE", "TAVILY")

#: Valeurs acceptées pour l'état d'une recherche.
VALEURS_RECHERCHE = ("SUCCESS", "FAILED", "BLOCKED")

#: Tables **cloisonnées** créées par cette migration.
#:
#: Le catalogue (`catalogue_versions`) est **global**, comme `skills` : c'est
#: une référence du produit, pas une donnée d'entreprise. Les propositions et
#: le journal des recherches web, en revanche, appartiennent à une
#: entreprise et sont donc cloisonnés.
TABLES_CLOISONNEES = [
    "catalogue_proposals",
    "web_search_runs",
]

#: Tables **globales** créées par cette migration.
TABLES_GLOBALES = [
    "catalogue_versions",
]


def upgrade() -> None:
    """Ajoute la veille technologique : catalogue versionné et propositions."""
    op.add_column(
        "skill_gaps",
        sa.Column(
            "catalogue_version",
            sa.String(length=32),
            nullable=True,
            comment="Version du catalogue des outils utilisée par l'analyse",
        ),
    )
    op.create_index(
        "ix_skill_gaps_catalogue_version",
        "skill_gaps",
        ["catalogue_version"],
    )

    op.create_table(
        "catalogue_versions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "version",
            sa.String(length=32),
            nullable=False,
            comment="Version du catalogue, citée par les analyses",
        ),
        sa.Column(
            "sha256",
            sa.String(length=64),
            nullable=False,
            comment="Empreinte SHA-256 du contenu canonique",
        ),
        sa.Column(
            "contenu",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            comment="Contenu canonique du catalogue à cette version",
        ),
        sa.Column(
            "origine",
            sa.String(length=32),
            nullable=False,
            server_default="INITIAL",
            comment="Origine de la version",
        ),
        sa.Column(
            "proposal_id",
            sa.Uuid(),
            nullable=True,
            comment="Proposition à l'origine de la version, si elle vient d'une approbation",
        ),
        sa.Column("note", sa.Text(), nullable=True, comment="Ce que cette version change"),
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
        sa.PrimaryKeyConstraint("id", name=op.f("pk_catalogue_versions")),
    )
    # L'unicité de `version` est portée par un **index unique** — c'est
    # ce que produit le modèle (`unique=True, index=True`). Une contrainte
    # d'unicité supplémentaire serait redondante, et `alembic check` la
    # signalerait comme une divergence entre le modèle et le schéma.
    op.create_index(
        "ix_catalogue_versions_version",
        "catalogue_versions",
        ["version"],
        unique=True,
    )
    op.create_index("ix_catalogue_versions_sha256", "catalogue_versions", ["sha256"])
    op.create_index("ix_catalogue_versions_proposal_id", "catalogue_versions", ["proposal_id"])

    op.create_table(
        "catalogue_proposals",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "organization_id",
            sa.Uuid(),
            nullable=False,
        ),
        sa.Column(
            "outil", sa.String(length=160), nullable=False, comment="Outil proposé, normalisé"
        ),
        sa.Column(
            "libelle", sa.String(length=160), nullable=False, comment="Libellé lisible proposé"
        ),
        sa.Column("famille", sa.String(length=160), nullable=False, comment="Famille de l'outil"),
        sa.Column(
            "justification", sa.Text(), nullable=False, comment="Justification rédigée par l'agent"
        ),
        sa.Column(
            "sources",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            comment="Sources citées, avec leur date",
        ),
        sa.Column(
            "competence_code",
            sa.String(length=64),
            nullable=True,
            comment="Compétence suivie visée, si l'administrateur en choisit une",
        ),
        sa.Column(
            "statut",
            sa.Enum(
                *VALEURS_STATUT, name="catalogue_proposal_status", native_enum=False, length=32
            ),
            server_default="PENDING",
            nullable=False,
        ),
        sa.Column(
            "origine",
            sa.Enum(
                *VALEURS_ORIGINE, name="catalogue_proposal_origin", native_enum=False, length=32
            ),
            server_default="SIGNAL_LOCAL",
            nullable=False,
        ),
        sa.Column(
            "catalogue_version",
            sa.String(length=32),
            nullable=False,
            comment="Version du catalogue en vigueur au moment de la proposition",
        ),
        sa.Column(
            "version_appliquee",
            sa.String(length=32),
            nullable=True,
            comment="Version du catalogue produite par l'approbation",
        ),
        sa.Column("decide_par", sa.String(length=64), nullable=True, comment="Compte ayant décidé"),
        sa.Column(
            "decide_le", sa.DateTime(timezone=True), nullable=True, comment="Date de la décision"
        ),
        sa.Column("motif", sa.Text(), nullable=True, comment="Motif de la décision"),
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
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_catalogue_proposals_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_catalogue_proposals")),
    )
    op.create_index("ix_catalogue_proposals_outil", "catalogue_proposals", ["outil"])
    op.create_index("ix_catalogue_proposals_statut", "catalogue_proposals", ["statut"])
    op.create_index(
        "ix_catalogue_proposals_organization_id",
        "catalogue_proposals",
        ["organization_id"],
    )
    op.create_index(
        "uq_catalogue_proposals_pending",
        "catalogue_proposals",
        ["organization_id", "outil"],
        unique=True,
        postgresql_where=sa.text("statut = 'PENDING'"),
    )

    op.create_table(
        "web_search_runs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "organization_id",
            sa.Uuid(),
            nullable=False,
        ),
        sa.Column(
            "provider",
            sa.Enum(*VALEURS_FOURNISSEUR, name="web_search_provider", native_enum=False, length=32),
            nullable=False,
        ),
        sa.Column("requete", sa.String(length=512), nullable=False, comment="Requête émise"),
        sa.Column(
            "statut",
            sa.Enum(*VALEURS_RECHERCHE, name="web_search_status", native_enum=False, length=32),
            server_default="SUCCESS",
            nullable=False,
        ),
        sa.Column("resultats", sa.Integer(), server_default="0", nullable=False),
        sa.Column("code_erreur", sa.String(length=64), nullable=True),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_web_search_runs_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_web_search_runs")),
    )
    op.create_index("ix_web_search_runs_statut", "web_search_runs", ["statut"])
    op.create_index("ix_web_search_runs_at", "web_search_runs", ["at"])
    op.create_index(
        "ix_web_search_runs_organization_id",
        "web_search_runs",
        ["organization_id"],
    )


def downgrade() -> None:
    """Retire la veille technologique."""
    op.drop_index("ix_web_search_runs_organization_id", table_name="web_search_runs")
    op.drop_index("ix_web_search_runs_at", table_name="web_search_runs")
    op.drop_index("ix_web_search_runs_statut", table_name="web_search_runs")
    op.drop_table("web_search_runs")

    op.drop_index("uq_catalogue_proposals_pending", table_name="catalogue_proposals")
    op.drop_index("ix_catalogue_proposals_organization_id", table_name="catalogue_proposals")
    op.drop_index("ix_catalogue_proposals_statut", table_name="catalogue_proposals")
    op.drop_index("ix_catalogue_proposals_outil", table_name="catalogue_proposals")
    op.drop_table("catalogue_proposals")

    op.drop_index("ix_catalogue_versions_proposal_id", table_name="catalogue_versions")
    op.drop_index("ix_catalogue_versions_sha256", table_name="catalogue_versions")
    op.drop_index("ix_catalogue_versions_version", table_name="catalogue_versions")
    op.drop_table("catalogue_versions")

    op.drop_index("ix_skill_gaps_catalogue_version", table_name="skill_gaps")
    op.drop_column("skill_gaps", "catalogue_version")
