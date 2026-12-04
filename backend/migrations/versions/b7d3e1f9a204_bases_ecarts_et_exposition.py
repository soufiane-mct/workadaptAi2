"""Bases d'écart et exposition de compétence.

Cette révision est additive et compatible avec les données existantes :

- `skill_gaps.basis` distingue un écart vérifié d'une simple exposition. Les
  lignes déjà présentes sont des écarts vérifiés : elles conservent leur
  valeur par défaut `VERIFIED` ;
- la colonne générée `gap` est recalculée : pour une ligne `VERIFIED`, la
  formule est inchangée ; pour une ligne `EXPOSITION`, le déficit est nul par
  construction, car une exposition n'est jamais une preuve de maîtrise ;
- les contraintes CHECK sont étendues (`EXPOSITION`, `SUSPENDU`,
  `SKILL_EXPOSED`) sans retirer aucune valeur déjà acceptée.

Aucune donnée n'est supprimée ni réécrite par cette révision.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "b7d3e1f9a204"
down_revision = "c6d7e8f90112"
branch_labels = None
depends_on = None

SOURCES_ESTIMATION = ("OBSERVED", "DECLARED", "ASSESSED", "CERTIFIED", "EXPOSITION")
BASES_ECART = ("VERIFIED", "EXPOSITION")
CYCLE_ECART = (
    "NOUVEAU",
    "EN_ATTENTE",
    "RECONNU",
    "EN_FORMATION",
    "PARTIELLEMENT_RESOLU",
    "RESOLU",
    "TOUJOURS_OUVERT",
    "SUSPENDU",
)
TYPES_NOTIFICATION = (
    "GAP_DETECTED",
    "GAP_QUEUED",
    "TRAINING_SUBMITTED",
    "TRAINING_APPROVED",
    "TRAINING_REJECTED",
    "CHANGES_REQUESTED",
    "TRAINING_STARTED",
    "TRAINING_MILESTONE",
    "TRAINING_STEP_REJECTED",
    "TRAINING_COMPLETED",
    "EVALUATION_READY",
    "EVALUATION_PASSED",
    "EVALUATION_FAILED",
    "CERTIFICATE_ISSUED",
    "REMEDIATION_CREATED",
    "COLLECTION_FAILED",
    "PROFILE_UPDATED",
    "SKILL_EXPOSED",
)


def _liste(valeurs: tuple[str, ...]) -> str:
    """Liste SQL de valeurs, avec les guillemets échappés."""
    return ", ".join(f"'{valeur}'" for valeur in valeurs)


def upgrade() -> None:
    # --- Source d'estimation : ajout de l'exposition -------------------------
    op.drop_constraint(op.f("ck_skill_estimates_skill_source"), "skill_estimates", type_="check")
    op.create_check_constraint(
        op.f("ck_skill_estimates_skill_source"),
        "skill_estimates",
        f"source IN ({_liste(SOURCES_ESTIMATION)})",
    )

    # --- Base de l'écart ----------------------------------------------------
    op.add_column(
        "skill_gaps",
        sa.Column(
            "basis",
            sa.String(length=32),
            nullable=False,
            server_default="VERIFIED",
        ),
    )
    op.create_check_constraint(
        op.f("ck_skill_gaps_gap_basis"),
        "skill_gaps",
        f"basis IN ({_liste(BASES_ECART)})",
    )

    # --- Cycle de vie : ajout de la suspension ------------------------------
    op.drop_constraint(op.f("ck_skill_gaps_gap_lifecycle"), "skill_gaps", type_="check")
    op.create_check_constraint(
        op.f("ck_skill_gaps_gap_lifecycle"),
        "skill_gaps",
        f"status IN ({_liste(CYCLE_ECART)})",
    )

    # --- Colonne générée : le déficit d'une exposition est nul --------------
    # PostgreSQL ne permet pas de modifier l'expression d'une colonne
    # générée : elle est donc recréée. Les niveaux courant et cible sont
    # conservés, et le déficit est recalculé à l'identique pour les lignes
    # vérifiées.
    op.drop_column("skill_gaps", "gap")
    op.add_column(
        "skill_gaps",
        sa.Column(
            "gap",
            sa.SmallInteger(),
            sa.Computed(
                "CASE WHEN basis = 'EXPOSITION' THEN 0 "
                "ELSE GREATEST(0, target_level - current_level) END",
                persisted=True,
            ),
            nullable=False,
        ),
    )

    # --- Notification d'exposition ------------------------------------------
    op.drop_constraint(op.f("ck_notifications_notification_type"), "notifications", type_="check")
    op.create_check_constraint(
        op.f("ck_notifications_notification_type"),
        "notifications",
        f"type IN ({_liste(TYPES_NOTIFICATION)})",
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_notifications_notification_type"), "notifications", type_="check")
    op.create_check_constraint(
        op.f("ck_notifications_notification_type"),
        "notifications",
        f"type IN ({_liste(t for t in TYPES_NOTIFICATION if t != 'SKILL_EXPOSED')})",
    )

    # Les lignes d'exposition n'ont pas de déficit : les remettre à `VERIFIED`
    # les ferait réapparaître comme un déficit vérifié. Elles sont donc
    # supprimées avant de restaurer la colonne calculée d'origine.
    op.execute("DELETE FROM skill_gaps WHERE basis = 'EXPOSITION'")

    op.drop_column("skill_gaps", "gap")
    op.add_column(
        "skill_gaps",
        sa.Column(
            "gap",
            sa.SmallInteger(),
            sa.Computed("GREATEST(0, target_level - current_level)", persisted=True),
            nullable=False,
        ),
    )

    op.drop_constraint(op.f("ck_skill_gaps_gap_lifecycle"), "skill_gaps", type_="check")
    op.create_check_constraint(
        op.f("ck_skill_gaps_gap_lifecycle"),
        "skill_gaps",
        f"status IN ({_liste(c for c in CYCLE_ECART if c != 'SUSPENDU')})",
    )

    op.drop_constraint(op.f("ck_skill_gaps_gap_basis"), "skill_gaps", type_="check")
    op.drop_column("skill_gaps", "basis")

    op.drop_constraint(op.f("ck_skill_estimates_skill_source"), "skill_estimates", type_="check")
    op.create_check_constraint(
        op.f("ck_skill_estimates_skill_source"),
        "skill_estimates",
        f"source IN ({_liste(s for s in SOURCES_ESTIMATION if s != 'EXPOSITION')})",
    )
