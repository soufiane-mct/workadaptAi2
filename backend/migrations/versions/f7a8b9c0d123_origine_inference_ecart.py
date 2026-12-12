"""Origine, source et divergence de l'inférence d'écart.

L'inférence affichée sur une fiche d'écart porte désormais sa provenance :

- `inference_origin` — l'inférence vient des **règles du serveur**
  (`DETERMINISTE`) ou elle a été **rédigée** par l'agent « analyste » puis
  validée par le serveur (`AGENT`). Cette valeur est décidée par le serveur :
  elle n'est jamais recopiée depuis la sortie du modèle ;
- `inference_model` — le modèle **réellement** utilisé, quand l'inférence
  vient d'un agent ;
- `inference_at` — la date de production ;
- `inference_run_id` — l'exécution d'agent à l'origine de l'inférence. Elle
  est **effacée** si la trace d'exécution disparaît : l'inférence, elle,
  reste affichée telle quelle ;
- `inference_hash` — l'empreinte du contenu de l'écart au moment de
  l'inférence. C'est la clé de **cache** de l'analyse quotidienne : à contenu
  identique, l'inférence n'est pas régénérée ;
- `inference_sources` — les faits **cités** par l'inférence, avec leur
  portée ;
- `inference_divergence` — la divergence **détectée par le serveur** entre
  la déclaration du collaborateur et l'activité observée sur son poste.

Pourquoi cette traçabilité est nécessaire : une déduction rédigée par une
IA doit être distinguable d'une règle du serveur **par la donnée elle-même**,
pas par une promesse d'interface. Le collaborateur doit pouvoir savoir d'où
vient ce qu'il lit, et relire les faits sur lesquels cela repose.

La migration est **additive et réversible** : elle ajoute six colonnes et
une clé étrangère, sans rien effacer ni réécrire. La valeur par défaut est
`DETERMINISTE` : tous les écarts existants restent, à juste titre, des
écarts dont l'inférence vient des règles du serveur.

Usage :
    python -m alembic upgrade head
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "f7a8b9c0d123"
down_revision = "e6f7a8b9c012"
branch_labels = None
depends_on = None

#: Valeurs acceptées pour l'origine d'une inférence.
VALEURS_ORIGINE = ("DETERMINISTE", "AGENT")


def upgrade() -> None:
    """Ajoute la traçabilité de l'inférence aux écarts de compétence."""
    op.add_column(
        "skill_gaps",
        sa.Column(
            "inference_origin",
            sa.Enum(
                *VALEURS_ORIGINE,
                name="inference_origin",
                native_enum=False,
                create_constraint=True,
                length=32,
            ),
            server_default="DETERMINISTE",
            nullable=False,
            comment="Origine de l'inférence : règle du serveur ou rédaction par un agent",
        ),
    )
    op.add_column(
        "skill_gaps",
        sa.Column(
            "inference_model",
            sa.String(length=120),
            nullable=True,
            comment="Modèle réellement utilisé pour produire l'inférence",
        ),
    )
    op.add_column(
        "skill_gaps",
        sa.Column(
            "inference_at",
            sa.DateTime(timezone=True),
            nullable=True,
            comment="Date de production de l'inférence",
        ),
    )
    op.add_column(
        "skill_gaps",
        sa.Column(
            "inference_run_id",
            sa.Uuid(),
            nullable=True,
            comment="Exécution d'agent ayant produit l'inférence",
        ),
    )
    op.create_foreign_key(
        "fk_skill_gaps_inference_run_id",
        "skill_gaps",
        "agent_runs",
        ["inference_run_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(
        "ix_skill_gaps_inference_run_id",
        "skill_gaps",
        ["inference_run_id"],
        unique=False,
    )
    op.add_column(
        "skill_gaps",
        sa.Column(
            "inference_hash",
            sa.String(length=64),
            nullable=True,
            comment="Empreinte du contenu de l'écart au moment de l'inférence",
        ),
    )
    op.create_index(
        "ix_skill_gaps_inference_hash",
        "skill_gaps",
        ["inference_hash"],
        unique=False,
    )
    op.add_column(
        "skill_gaps",
        sa.Column(
            "inference_sources",
            sa.JSON().with_variant(postgresql.JSONB(), "postgresql"),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
            comment="Faits cités par l'inférence, avec leur portée",
        ),
    )
    op.add_column(
        "skill_gaps",
        sa.Column(
            "inference_divergence",
            sa.JSON().with_variant(postgresql.JSONB(), "postgresql"),
            nullable=True,
            comment="Divergence détectée par le serveur entre déclaration et observation",
        ),
    )


def downgrade() -> None:
    """Retire la traçabilité de l'inférence aux écarts de compétence.

    Le retrait est destructif pour l'information portée : les inférences
    rédigées par un agent redeviennent, en base, des inférences de règles du
    serveur. C'est le comportement attendu d'un retour arrière — le serveur
    redevient cohérent avec le schéma précédent.
    """
    op.drop_column("skill_gaps", "inference_divergence")
    op.drop_column("skill_gaps", "inference_sources")
    op.drop_index("ix_skill_gaps_inference_hash", table_name="skill_gaps")
    op.drop_column("skill_gaps", "inference_hash")
    op.drop_index("ix_skill_gaps_inference_run_id", table_name="skill_gaps")
    op.drop_constraint(
        "fk_skill_gaps_inference_run_id", "skill_gaps", type_="foreignkey"
    )
    op.drop_column("skill_gaps", "inference_run_id")
    op.drop_column("skill_gaps", "inference_at")
    op.drop_column("skill_gaps", "inference_model")
    op.drop_column("skill_gaps", "inference_origin")
