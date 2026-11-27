"""Non-régressions sur le schéma PostgreSQL réellement créé."""

from datetime import UTC, datetime

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.models import CollectionEvent
from app.models.enums import CollectionEventType, CollectionSource

TABLES_ATTENDUES = {
    "users",
    "refresh_tokens",
    "devices",
    "employee_profiles",
    "consents",
    "consent_events",
    "skills",
    "skill_estimates",
    "skill_estimate_history",
    "skill_gaps",
    "evidence",
    "collection_runs",
    "collection_events",
    "data_sources",
    "training_requests",
    "programs",
    "training_progress",
    "step_evidence",
    "evaluations",
    "evaluation_records",
    "certificates",
    "remediations",
    "notifications",
    "audit_entries",
    "kpi_snapshots",
    "tech_signals",
}

TABLES_OWNER = {
    "users",
    "devices",
    "employee_profiles",
    "consents",
    "consent_events",
    "skill_estimates",
    "skill_estimate_history",
    "skill_gaps",
    "evidence",
    "collection_runs",
    "collection_events",
    "data_sources",
    "training_requests",
    "training_progress",
    "step_evidence",
    "evaluations",
    "evaluation_records",
    "certificates",
    "remediations",
    "notifications",
    "audit_entries",
    "tech_signals",
}


def test_toutes_les_tables_du_domaine_existent(engine) -> None:
    with engine.connect() as connection:
        rows = connection.execute(
            text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
        ).scalars()
        tables = set(rows)

    assert tables >= TABLES_ATTENDUES


def test_chaque_table_metier_reste_rattachee_a_un_proprietaire(engine) -> None:
    with engine.connect() as connection:
        rows = connection.execute(
            text(
                "SELECT table_name, column_name FROM information_schema.columns "
                "WHERE table_schema = 'public' AND column_name = 'employee_id'"
            )
        ).all()

    colonnes = {row[0] for row in rows}
    assert colonnes >= TABLES_OWNER


def test_ecart_calcule_par_postgres(engine) -> None:
    with engine.connect() as connection:
        ligne = connection.execute(
            text(
                "SELECT is_generated FROM information_schema.columns "
                "WHERE table_name = 'skill_gaps' AND column_name = 'gap'"
            )
        ).scalar()

    assert ligne == "ALWAYS"


def test_seuil_de_reussite_stocke_par_programme(engine) -> None:
    with engine.connect() as connection:
        defaut = connection.execute(
            text(
                "SELECT column_default FROM information_schema.columns "
                "WHERE table_name = 'programs' AND column_name = 'pass_score'"
            )
        ).scalar()

    assert "75" in str(defaut)


def test_deduplication_des_evenements_de_collecte(session) -> None:
    evenement = CollectionEvent(
        employee_id="emp-0001",
        event_id="evt-001",
        source=CollectionSource.COLLECTOR,
        event_type=CollectionEventType.APP_USAGE,
        occurred_at=datetime.now(UTC),
        label="Activité observée",
    )
    session.add(evenement)
    session.commit()

    doublon = CollectionEvent(
        employee_id="emp-0001",
        event_id="evt-001",
        source=CollectionSource.COLLECTOR,
        event_type=CollectionEventType.APP_USAGE,
        occurred_at=datetime.now(UTC),
        label="Activité observée deux fois",
    )
    session.add(doublon)

    with pytest.raises(IntegrityError):
        session.commit()
    session.rollback()
