"""Tests de **lot et de quota** de l'analyse quotidienne — sans accès réseau.

L'analyse quotidienne est la seule fonction du produit qui risquerait un
appel par collaborateur si elle est mal construite. Ces tests prouvent les
trois règles qui la rendent tenable en palier gratuit :

1. **un appel par lot, pas par collaborateur** — trente collaborateurs
   tiennent en quelques appels, pas en trente, et chaque lot tient sous le
   plafond de tokens par minute du compte ;
2. **le cache évite l'appel inutile** — à contenu d'écart identique, rien
   n'est renvoyé au fournisseur ;
3. **un quota atteint ne casse rien** — le lot attend le lendemain, et les
   écarts gardent l'inférence des règles du serveur.

Le fournisseur est **doublé** : aucun appel ne part vers Groq.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from app.agents import analyst
from app.core.config import settings
from app.models import AgentJob
from app.models.enums import AgentJobStatus, InferenceOrigin
from app.services.llm.base import QuotaDepasse, ReponseLLM, estimer_tokens_entree
from app.worker import _construire_requete, executer, traiter_un_job
from tests.agents.test_analyst import AnalystDouble, _collaborateur, _deposer, _ecarts


def _budget_respecte(job: AgentJob) -> bool:
    """Vrai si le lot déposé passe la vérification de taille du fournisseur."""
    from app.services import agent_registry

    requete = _construire_requete(
        agent_registry.obtenir(analyst.AGENT), dict(job.payload)
    )
    return (
        estimer_tokens_entree(requete.messages, requete.schema)
        + requete.max_tokens
        <= settings.llm_minute_token_budget
    )


# --------------------------------------------------------------------------
# Le lot : combien d'appels pour combien de collaborateurs ?
# --------------------------------------------------------------------------


def test_trente_collaborateurs_tiennent_en_quelques_appels(session) -> None:
    """Trente collaborateurs : quelques lots bornés, jamais trente appels."""
    for index in range(1, 31):
        _collaborateur(session, index)

    resultat = _deposer(session)
    assert resultat.ecarts_a_analyser == 30
    assert 1 < resultat.lots < 30, "l'analyse doit rester agrégée par lots"
    assert len(resultat.jobs) == resultat.lots

    # Chaque lot porte au plus `TAILLE_LOT` écarts, et tient sous le budget.
    jobs = session.scalars(select(AgentJob).where(AgentJob.agent_name == analyst.AGENT)).all()
    assert len(jobs) == resultat.lots
    tailles = [len(job.payload["ecarts"]) for job in jobs]
    assert sum(tailles) == 30
    assert all(1 <= taille <= analyst.TAILLE_LOT for taille in tailles)
    assert all(
        _budget_respecte(job) for job in jobs
    ), "chaque lot doit tenir sous le plafond de tokens par minute"

    fournisseur = AnalystDouble()
    executer(session, fournisseur_llm=fournisseur, max_jobs=resultat.lots + 2)
    session.commit()

    assert len(fournisseur.appels) == resultat.lots, "un appel par lot, et rien de plus"

    ecarts = _ecarts(session)
    assert len(ecarts) == 30
    assert all(ecart.inference_origin == InferenceOrigin.AGENT for ecart in ecarts)


def test_un_lot_ne_depasse_pas_la_taille_prevue(session) -> None:
    """La taille de lot est une **contrainte**, pas une moyenne."""
    for index in range(1, 46):
        _collaborateur(session, index)

    resultat = _deposer(session)
    assert resultat.ecarts_a_analyser == 45
    assert analyst.TAILLE_LOT == 15
    jobs = session.scalars(select(AgentJob).where(AgentJob.agent_name == analyst.AGENT)).all()
    assert len(jobs) == resultat.lots
    tailles = [len(job.payload["ecarts"]) for job in jobs]
    assert sum(tailles) == 45
    assert all(taille <= analyst.TAILLE_LOT for taille in tailles)
    assert all(_budget_respecte(job) for job in jobs)


def test_le_lot_est_idempotent(session) -> None:
    """Déposer deux fois le même lot ne crée qu'un travail."""
    _collaborateur(session, 1)

    _deposer(session)
    second = _deposer(session)

    jobs = session.scalars(select(AgentJob).where(AgentJob.agent_name == analyst.AGENT)).all()
    assert len(jobs) == 1
    assert second.lots == 1
    assert second.jobs == [str(jobs[0].id)]


# --------------------------------------------------------------------------
# Le cache : à contenu identique, pas d'appel
# --------------------------------------------------------------------------


def test_le_cache_evite_un_second_appel(session) -> None:
    """Le second dépôt ne renvoie rien : l'inférence est déjà à jour."""
    for index in range(1, 4):
        _collaborateur(session, index)

    _deposer(session)
    premier = AnalystDouble()
    executer(session, fournisseur_llm=premier, max_jobs=5)
    session.commit()
    assert len(premier.appels) == 1

    second = _deposer(session)
    assert second.ecarts_en_cache == 3
    assert second.ecarts_a_analyser == 0
    assert second.lots == 0
    assert second.jobs == []

    encore = AnalystDouble()
    executer(session, fournisseur_llm=encore, max_jobs=5)
    session.commit()
    assert encore.appels == [], "aucun appel ne doit partir"


def test_un_ecart_modifie_reprend_le_cache(session) -> None:
    """Un écart dont le contenu a bougé est de nouveau analysé."""
    _collaborateur(session, 1)
    _deposer(session)
    executer(session, fournisseur_llm=AnalystDouble(), max_jobs=5)
    session.commit()

    ecart = _ecarts(session)[0]
    assert ecart.inference_origin == InferenceOrigin.AGENT

    # Le niveau change : le contenu de l'écart n'est plus le même.
    ecart.current_level = 35
    session.flush()

    resultat = _deposer(session)
    assert resultat.ecarts_en_cache == 0
    assert resultat.ecarts_a_analyser == 1
    assert resultat.lots == 1


# --------------------------------------------------------------------------
# Le quota : un quota atteint ne casse rien
# --------------------------------------------------------------------------


class FournisseurQuota(AnalystDouble):
    """Fournisseur qui refuse l'appel : le quota du jour est atteint."""

    def completer(self, requete) -> ReponseLLM:
        raise QuotaDepasse("quota du palier gratuit atteint")


def test_un_quota_atteint_renvoie_le_lot_en_attente(session) -> None:
    """Le lot attend la reprise du fournisseur : il n'est ni perdu, ni signalé en erreur.

    La fenêtre de quota du fournisseur est **par minute** : le lot doit
    donc retenter au délai demandé (`retry-after`), et non au lendemain.
    """
    for index in range(1, 4):
        _collaborateur(session, index)
    _deposer(session)

    resultat = traiter_un_job(session, fournisseur_llm=FournisseurQuota())
    session.commit()

    assert resultat is not None
    assert resultat.status == AgentJobStatus.PENDING
    assert resultat.error_code == "QUOTA_ATTEINT"

    job = session.scalar(
        select(AgentJob).where(AgentJob.agent_name == analyst.AGENT).order_by(AgentJob.created_at)
    )
    assert job is not None
    assert job.status == AgentJobStatus.PENDING
    maintenant = datetime.now(UTC)
    assert job.available_at > maintenant
    # La reprise est courte et bornée : jamais « au lendemain ».
    delai = (job.available_at - maintenant).total_seconds()
    assert 30 <= delai <= 65
    assert job.available_at < maintenant + timedelta(hours=1)

    # Les écarts gardent l'inférence des règles du serveur.
    for ecart in _ecarts(session):
        assert ecart.inference_origin == InferenceOrigin.DETERMINISTE


def test_un_plafond_de_requetes_empêche_l_appel(session, monkeypatch) -> None:
    """Le quota est vérifié **avant** l'appel : rien n'est consommé."""
    from app.services.llm import quota as quota_llm

    for index in range(1, 4):
        _collaborateur(session, index)
    _deposer(session)

    monkeypatch.setattr(
        quota_llm,
        "peut_appeler",
        lambda session, **kwargs: (False, "QUOTA_REQUETES"),
    )

    fournisseur = AnalystDouble()
    resultat = traiter_un_job(session, fournisseur_llm=fournisseur)
    session.commit()

    assert resultat is not None
    assert resultat.status == AgentJobStatus.PENDING
    assert resultat.error_code == "QUOTA_REQUETES"
    assert fournisseur.appels == [], "aucun appel ne doit partir"


def test_le_travail_reste_rejouable_apres_un_quota(session) -> None:
    """Un lot mis en attente peut être repris : rien n'est perdu."""
    for index in range(1, 4):
        _collaborateur(session, index)
    _deposer(session)

    traiter_un_job(session, fournisseur_llm=FournisseurQuota())
    session.commit()

    # Le lendemain, le quota repart : le même lot est disponible, et il est
    # repris tel quel, sans être redéposé.
    job = session.scalar(select(AgentJob).where(AgentJob.agent_name == analyst.AGENT))
    assert job is not None
    job.available_at = datetime.now(UTC)
    session.flush()

    fournisseur = AnalystDouble()
    executer(session, fournisseur_llm=fournisseur, max_jobs=5)
    session.commit()

    assert len(fournisseur.appels) == 1
    for ecart in _ecarts(session):
        assert ecart.inference_origin == InferenceOrigin.AGENT


# --------------------------------------------------------------------------
# Le garde-fou de confidentialité
# --------------------------------------------------------------------------


def test_les_donnees_reelles_bloquent_l_analyse(session, monkeypatch) -> None:
    """Sans ZDR prouvée, l'analyse de données réelles n'est pas engagée."""
    monkeypatch.setattr(settings, "llm_allow_real_data", False)

    _collaborateur(session, 1)
    resultat = analyst.deposer_analyse_quotidienne(session, donnees_reelles=True)
    session.flush()

    assert resultat.bloque == "DONNEES_REELLES_BLOQUEES"
    assert resultat.lots == 0
    assert resultat.jobs == []
    assert resultat.message
    assert "rétention zéro" in resultat.message

    jobs = session.scalars(select(AgentJob).where(AgentJob.agent_name == analyst.AGENT)).all()
    assert jobs == [], "aucun travail ne doit être déposé"


def test_une_charge_synthetique_reste_possible(session, monkeypatch) -> None:
    """Une charge synthétique n'est pas bloquée : elle ne porte aucune donnée."""
    monkeypatch.setattr(settings, "llm_allow_real_data", False)

    _collaborateur(session, 1)
    resultat = analyst.deposer_analyse_quotidienne(session, donnees_reelles=False)
    session.flush()

    assert resultat.bloque is None
    assert resultat.lots == 1
    assert resultat.jobs


def test_une_organisation_non_synthetique_ne_peut_pas_declencher_le_chemin_synthetique(
    session, monkeypatch
) -> None:
    """Seule une organisation explicitement synthétique peut le faire.

    Sans cette déclaration, le chemin « charge utile synthétique » est
    fermé : c'est ce qui empêche une déclaration abusive de contourner
    l'exigence de rétention zéro.
    """
    monkeypatch.setattr(settings, "llm_synthetic_organization_slugs", "")

    _collaborateur(session, 1)
    resultat = analyst.deposer_analyse_quotidienne(session, donnees_reelles=False)
    session.flush()

    assert resultat.bloque == "ORGANISATION_NON_SYNTHETIQUE"
    assert resultat.lots == 0
    assert resultat.jobs == []
    assert resultat.message

    jobs = session.scalars(select(AgentJob).where(AgentJob.agent_name == analyst.AGENT)).all()
    assert jobs == [], "aucun travail ne doit être déposé"


# --------------------------------------------------------------------------
# La minimisation : rien de personnel dans la charge utile
# --------------------------------------------------------------------------


def test_la_charge_transmise_ne_porte_ni_matricule_ni_table(session) -> None:
    """La table de correspondance ne part jamais vers le fournisseur."""
    from app.services import agent_registry
    from app.worker import _construire_requete

    _collaborateur(session, 1)
    _deposer(session)

    job = session.scalar(select(AgentJob).where(AgentJob.agent_name == analyst.AGENT))
    assert job is not None
    requete = _construire_requete(agent_registry.obtenir(analyst.AGENT), dict(job.payload))
    contenu = requete.messages[1]["content"]
    charge = json.loads(contenu)

    assert analyst.CLE_CIBLES not in charge
    assert analyst.CLE_LOT not in charge
    assert "donnees_reelles" not in charge
    assert "emp-t7-001" not in contenu
    # Les faits cités le sont par leur identifiant, jamais par le collaborateur.
    for ecart in charge["ecarts"]:
        for fait in ecart["faits"]:
            assert "emp-t7" not in str(fait)
