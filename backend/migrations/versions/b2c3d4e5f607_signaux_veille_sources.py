"""Signaux de veille technologique : sources, competence et etat.

Cette migration rend la table `tech_signals` **utilisable** : elle ne
portait, jusqu'ici, que des colonnes generiques (`title`, `summary`,
`source`, `url`, `relevance`) et aucun code ne l'ecrivait. Elle est
**strictement additive** :

- aucune colonne n'est supprimee ;
- aucune ligne n'est modifiee ni supprimee ;
- chaque nouvelle colonne porte une valeur par defaut, si bien que les
  eventuelles lignes deja presentes restent lisibles.

Ce que la migration ajoute :

1. `skill_code` / `competence_label` — le signal est rattache a une
   competence du referentiel, sans quoi il ne peut ni produire un ecart,
   ni etre propose au bon collaborateur ;
2. `nature` / `importance` — la nature et le degre d'importance de
   l'exigence de marche, tels que la veille les a etablis ;
3. `explicite` — pourquoi cette exigence compte ;
4. `source_title` / `source_date` / `retrieved_at` — la provenance
   complete : la date de **publication** de la source et la date de
   **consultation** sont distinctes, comme pour les exigences de marche ;
5. `market_requirement_id` — le lien vers l'exigence de marche qui a
   produit le signal : un signal n'est jamais detaché de sa source ;
6. `signal_hash` — l'empreinte qui rend la projection idempotente : la
   veille quotidienne ne duplique pas les signaux ;
7. `status` / `dismissed_at` — l'etat decider par le collaborateur
   (`NOUVEAU`, `ECARTE`, `PROMU`) ;
8. `suggested_formats` — les formats de formation que le serveur
   recommande pour la competence concernee.

Usage :
    python -m alembic upgrade head
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "b2c3d4e5f607"
down_revision = "a1b2c3d4e5f6"
branch_labels = None
depends_on = None

#: Contrainte porteuse des etats possibles d'un signal.
#:
#: Alembic applique la convention de nommage `ck_%(table_name)s_%(constraint_name)s`
#: : le nom transmis est donc le suffixe, `signal_status`.
CONTRAINTE_STATUT = "signal_status"

#: Contrainte porteuse des natures possibles d'un signal.
CONTRAINTE_NATURE = "signal_nature"

#: Contrainte porteuse des importances possibles d'un signal.
CONTRAINTE_IMPORTANCE = "signal_importance"

#: Etats que le collaborateur peut donner a un signal.
STATUTS = ("NOUVEAU", "ECARTE", "PROMU")

#: Natures d'exigence reprises de la veille metier.
NATURES = ("TECHNOLOGIE", "CADRE", "OUTIL", "PRATIQUE", "EXIGENCE")

#: Degres d'importance repris de la veille metier.
IMPORTANCES = ("CRITIQUE", "IMPORTANTE", "EMERGENTE")


def upgrade() -> None:
    """Ajoute les colonnes de provenance, de competence et d'etat."""
    op.add_column(
        "tech_signals",
        sa.Column("skill_code", sa.String(length=64), nullable=False, server_default=""),
    )
    op.add_column(
        "tech_signals",
        sa.Column(
            "competence_label", sa.String(length=160), nullable=False, server_default=""
        ),
    )
    op.add_column(
        "tech_signals",
        sa.Column(
            "nature",
            sa.String(length=20),
            nullable=False,
            server_default="EXIGENCE",
        ),
    )
    op.add_column(
        "tech_signals",
        sa.Column(
            "importance",
            sa.String(length=20),
            nullable=False,
            server_default="IMPORTANTE",
        ),
    )
    op.add_column(
        "tech_signals",
        sa.Column("explicite", sa.Text(), nullable=False, server_default=""),
    )
    op.add_column(
        "tech_signals",
        sa.Column(
            "source_title", sa.String(length=255), nullable=False, server_default=""
        ),
    )
    op.add_column(
        "tech_signals",
        sa.Column("source_date", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "tech_signals",
        sa.Column(
            "retrieved_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )
    op.add_column(
        "tech_signals",
        sa.Column(
            "status",
            sa.String(length=20),
            nullable=False,
            server_default="NOUVEAU",
        ),
    )
    op.add_column(
        "tech_signals",
        sa.Column("dismissed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "tech_signals",
        sa.Column("signal_hash", sa.String(length=64), nullable=False, server_default=""),
    )
    op.add_column(
        "tech_signals",
        sa.Column(
            "suggested_formats",
            sa.JSON().with_variant(postgresql.JSONB(), "postgresql"),
            nullable=False,
            server_default=sa.text("'[]'"),
        ),
    )
    op.add_column(
        "tech_signals",
        sa.Column("market_requirement_id", sa.Uuid(), nullable=True),
    )
    op.create_foreign_key(
        "fk_tech_signals_market_requirement_id",
        "tech_signals",
        "market_requirements",
        ["market_requirement_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(
        "ix_tech_signals_market_requirement_id",
        "tech_signals",
        ["market_requirement_id"],
        unique=False,
    )
    op.create_check_constraint(
        CONTRAINTE_STATUT,
        "tech_signals",
        sa.text(f"status IN ({', '.join(repr(valeur) for valeur in STATUTS)})"),
    )
    op.create_check_constraint(
        CONTRAINTE_NATURE,
        "tech_signals",
        sa.text(f"nature IN ({', '.join(repr(valeur) for valeur in NATURES)})"),
    )
    op.create_check_constraint(
        CONTRAINTE_IMPORTANCE,
        "tech_signals",
        sa.text(f"importance IN ({', '.join(repr(valeur) for valeur in IMPORTANCES)})"),
    )
    #: L'unicite porte sur l'empreinte du signal : la projection reste
    #: idempotente. Les lignes sans empreinte — celles qui n'ont pas ete
    #: produites par la veille — sont exclues de l'index : elles ne
    #: doivent pas se bloquer entre elles.
    op.create_index(
        "uq_tech_signals_signal_hash",
        "tech_signals",
        ["organization_id", "employee_id", "signal_hash"],
        unique=True,
        postgresql_where=sa.text("signal_hash <> ''"),
    )


def downgrade() -> None:
    """Retire les colonnes ajoutees, sans toucher au reste."""
    op.drop_index("uq_tech_signals_signal_hash", table_name="tech_signals")
    #: L'index peut ne pas exister si la migration a été appliquée avant
    #: qu'il ne soit ajouté : la régression reste possible.
    op.execute("DROP INDEX IF EXISTS ix_tech_signals_market_requirement_id")
    op.drop_constraint(CONTRAINTE_IMPORTANCE, "tech_signals", type_="check")
    op.drop_constraint(CONTRAINTE_NATURE, "tech_signals", type_="check")
    op.drop_constraint(CONTRAINTE_STATUT, "tech_signals", type_="check")
    op.drop_constraint(
        "fk_tech_signals_market_requirement_id", "tech_signals", type_="foreignkey"
    )
    op.drop_column("tech_signals", "market_requirement_id")
    op.drop_column("tech_signals", "suggested_formats")
    op.drop_column("tech_signals", "signal_hash")
    op.drop_column("tech_signals", "dismissed_at")
    op.drop_column("tech_signals", "status")
    op.drop_column("tech_signals", "retrieved_at")
    op.drop_column("tech_signals", "source_date")
    op.drop_column("tech_signals", "source_title")
    op.drop_column("tech_signals", "explicite")
    op.drop_column("tech_signals", "importance")
    op.drop_column("tech_signals", "nature")
    op.drop_column("tech_signals", "competence_label")
    op.drop_column("tech_signals", "skill_code")
