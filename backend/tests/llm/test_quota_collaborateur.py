"""Quota quotidien **par collaborateur**.

Le quota de l'organisation protège le compte du fournisseur. Celui du
collaborateur protège l'entreprise d'un seul usage intensif : sans lui,
une analyse quotidienne répétée sur un effectif important consommerait pour
elle seule tout le budget de l'organisation, et les autres collaborateurs
n'auraient plus rien.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import AgentJob, AgentRun
from app.models.enums import AgentJobStatus, AgentRunStatus
from app.services.llm import quota


def _execution(
    session: Session,
    employee_id: str | None,
    *,
    tokens: int = 1000,
    statut: AgentRunStatus = AgentRunStatus.SUCCEEDED,
) -> AgentRun:
    """Crée un job et son exécution, pour un collaborateur donné."""
    job = AgentJob(
        agent_name="lecture_document",
        employee_id=employee_id,
        dedup_key=uuid.uuid4().hex,
        payload={"texte": "contenu synthétique"},
        status=AgentJobStatus.SUCCEEDED,
        attempts=1,
    )
    session.add(job)
    session.flush()
    execution = AgentRun(
        job_id=job.id,
        agent_name="lecture_document",
        model="openai/gpt-oss-120b",
        prompt_version=2,
        prompt_sha256="x" * 64,
        input_sha256="y" * 64,
        tokens_in=tokens,
        tokens_out=tokens // 2,
        cost_usd=0.001,
        latency_ms=10,
        status=statut,
        started_at=datetime.now(UTC),
    )
    session.add(execution)
    session.flush()
    return execution


def test_la_consommation_d_un_collaborateur_est_comptee_a_part(session) -> None:
    _execution(session, "emp-0001", tokens=1000)
    _execution(session, "emp-0002", tokens=2000)
    session.commit()

    premier = quota.consommation_collaborateur_du_jour(session, "emp-0001")
    second = quota.consommation_collaborateur_du_jour(session, "emp-0002")

    assert premier.requetes == 1
    assert premier.tokens == 1500
    assert second.requetes == 1
    assert second.tokens == 3000


def test_le_plafond_par_collaborateur_bloque_le_sixieme_appel(session, monkeypatch) -> None:
    monkeypatch.setattr(settings, "llm_daily_request_budget_per_employee", 2)

    _execution(session, "emp-0001")
    _execution(session, "emp-0001")
    session.commit()

    autorise, raison = quota.peut_appeler_collaborateur(session, "emp-0001")

    assert autorise is False
    assert raison == "QUOTA_COLLABORATEUR_REQUETES"


def test_un_collaborateur_sans_consommation_n_est_pas_bloque(session, monkeypatch) -> None:
    monkeypatch.setattr(settings, "llm_daily_request_budget_per_employee", 1)

    _execution(session, "emp-0001")
    session.commit()

    autorise, raison = quota.peut_appeler_collaborateur(session, "emp-0002")

    assert autorise is True
    assert raison is None


def test_le_plafond_de_tokens_par_collaborateur_est_verifie(session, monkeypatch) -> None:
    monkeypatch.setattr(settings, "llm_daily_token_budget_per_employee", 1000)

    _execution(session, "emp-0001", tokens=1000)
    session.commit()

    autorise, raison = quota.peut_appeler_collaborateur(session, "emp-0001")

    assert autorise is False
    assert raison == "QUOTA_COLLABORATEUR_TOKENS"


def test_le_plafond_de_l_organisation_prime_sur_ceui_du_collaborateur(session, monkeypatch) -> None:
    """L'organisation sature : le collaborateur n'est pas la question posée."""
    monkeypatch.setattr(settings, "llm_daily_request_budget", 1)
    monkeypatch.setattr(settings, "llm_daily_request_budget_per_employee", 100)

    _execution(session, "emp-0001")
    session.commit()

    autorise, raison = quota.peut_appeler_collaborateur(session, "emp-0001")

    assert autorise is False
    assert raison == "QUOTA_REQUETES"


def test_un_travail_sans_collaborateur_ne_tient_qu_au_quota_de_l_organisation(
    session, monkeypatch
) -> None:
    """Une passe de veille ne vise personne : le quota individuel ne s'applique pas."""
    monkeypatch.setattr(settings, "llm_daily_request_budget_per_employee", 0)

    _execution(session, None)
    session.commit()

    autorise, raison = quota.peut_appeler_collaborateur(session, None)

    assert autorise is True
    assert raison is None


def test_le_comptage_est_conservateur(session) -> None:
    """Une exécution échouée a consommé une requête : elle est comptée."""
    _execution(session, "emp-0001", statut=AgentRunStatus.FAILED)
    session.commit()

    consommation = quota.consommation_collaborateur_du_jour(session, "emp-0001")

    assert consommation.requetes == 1


def test_une_execution_non_terminee_ne_consomme_rien(session) -> None:
    _execution(session, "emp-0001", statut=AgentRunStatus.PENDING)
    session.commit()

    consommation = quota.consommation_collaborateur_du_jour(session, "emp-0001")

    assert consommation.requetes == 0


@pytest.mark.parametrize("statut", [AgentRunStatus.SUCCEEDED, AgentRunStatus.REJECTED])
def test_les_statuts_consommes_sont_comptes(session, statut: AgentRunStatus) -> None:
    _execution(session, "emp-0001", statut=statut)
    session.commit()

    consommation = quota.consommation_collaborateur_du_jour(session, "emp-0001")

    assert consommation.requetes == 1
