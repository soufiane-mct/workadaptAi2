"""Déduplication des événements de collecte par collaborateur.

Le collecteur calcule `event_id` à partir du seul contenu du fait observé
(application, titre, instant de début) : ni le poste, ni la personne n'y
figurent. La contrainte d'unicité globale sur `event_id` rendait donc deux
collaborateurs distincts mutuellement exclusifs — le second perdait la
totalité de ses observations, sans aucun écart ni aucune analyse.

La contrainte devient composite : (`employee_id`, `event_id`). Un fait reste
unique pour un collaborateur donné et l'est pour les autres.

Cette révision ne supprime aucune donnée : sous l'ancienne contrainte, deux
lignes ne pouvaient déjà pas partager le même `event_id`, donc aucun couple
(`employee_id`, `event_id`) n'est dupliqué. Le nouveau couple est donc
applicable directement.

Revision ID: e2f3a4b5c607
Revises: d9a4c6e8f012
Create Date: 2026-12-05 21:10:00.000000

"""

from collections.abc import Sequence

from alembic import op

revision: str = "e2f3a4b5c607"
down_revision: str | None = "d9a4c6e8f012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_constraint(
        "uq_collection_events_event_id",
        "collection_events",
        type_="unique",
    )
    op.create_unique_constraint(
        "uq_collection_events_employee_event_id",
        "collection_events",
        ["employee_id", "event_id"],
    )


def downgrade() -> None:
    op.drop_constraint(
        "uq_collection_events_employee_event_id",
        "collection_events",
        type_="unique",
    )
    op.create_unique_constraint(
        "uq_collection_events_event_id",
        "collection_events",
        ["event_id"],
    )
