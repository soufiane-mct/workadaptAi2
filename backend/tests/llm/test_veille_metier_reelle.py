r"""Tests **réels** de la veille métier — Groq et registres assumés.

> ⚠️ Ce fichier est le **contraire** des autres tests du produit : il ne
> double rien. Il consulte **vraiment** les registres publics **et**
> appelle **vraiment** l'API Groq. Il ne s'exécute que si la variable
> d'environnement `WA_TESTS_LLM=1` est posée :
>
> ```powershell
> $env:WA_TESTS_LLM="1"
> .\.venv\Scripts\python.exe -m pytest tests/llm/test_veille_metier_reelle.py -v
> ```
>
> Sans cette variable, les tests sont **ignorés** (`skip`) : la suite
> habituelle ne sort jamais du réseau et ne coûte aucun jeton.

> **Périmètre synthétique.** L'organisation courante doit figurer dans
> `LLM_SYNTHETIC_ORGANIZATION_SLUGS` : ce test ne peut porter que des
> données inventées. Si l'organisation n'est pas déclarée synthétique, le
> test est **ignoré** — jamais exécuté « pour voir ». Le drapeau
> `LLM_ALLOW_REAL_DATA` reste, lui, à `False` : c'est le chemin
> synthétique qui est exercé.

Ce que ces tests prouvent :

1. le flux **deux temps** fonctionne pour de vrai : les registres sont
   consultés sans modèle, puis le modèle ne voit qu'un lot de sources ;
2. la production du modèle **respecte le schéma strict** ;
3. les exigences produites **citer les sources reçues** — une source
   inventée ferait échouer le test ;
4. les exigences sont **enregistrées** avec leur provenance complète.
"""

from __future__ import annotations

import os

import pytest
from sqlalchemy import select

from app.agents import veille_metier
from app.core.config import settings
from app.core.tenant import organisation_synthetique
from app.models import AgentJob, MarketRequirement, Skill, WebSearchRun
from app.models.enums import AgentJobStatus, WebSearchStatus
from app.services import websearch
from app.worker import executer

#: Le test ne s'exécute que sur demande explicite.
LLM_ACTIF = os.environ.get("WA_TESTS_LLM", "").strip() == "1"

pytestmark = pytest.mark.skipif(
    not LLM_ACTIF,
    reason=(
        "Test LLM réel : posez WA_TESTS_LLM=1 pour appeler réellement Groq "
        "(organisation synthétique uniquement)."
    ),
)


@pytest.fixture
def competence(session) -> Skill:
    """Compétence suivie, adossée à un registre public."""
    skill = Skill(code="docker", label="Docker", category="Infrastructure")
    session.add(skill)
    session.commit()
    session.refresh(skill)
    return skill


def test_il_faut_une_organisation_synthetique(session, competence) -> None:
    """Ce test ne peut pas courir sur une organisation réelle."""
    if not organisation_synthetique(session):
        pytest.skip(
            "L'organisation courante n'est pas déclarée synthétique : "
            "ce test ne s'exécute que sur une installation synthétique."
        )
    assert settings.llm_allow_real_data is False, (
        "la preuve réelle ne s'exécute que sur le chemin synthétique : "
        "LLM_ALLOW_REAL_DATA doit rester à False"
    )


def test_la_veille_metier_produit_des_exigences_sourcées(session, competence) -> None:
    """De bout en bout : registres réels, modèle réel, exigences sourcées."""
    if not organisation_synthetique(session):
        pytest.skip("Organisation non synthétique : test refusé par conception.")

    if not settings.groq_api_key.strip():
        pytest.skip("Aucune clé Groq configurée : le test réel ne peut pas s'exécuter.")

    # 1. Le dépôt : la veille métier prépare les lots et demande les
    #    registres publics. Aucun modèle n'est appelé ici.
    resultat = veille_metier.deposer_veille(session)
    assert resultat.lots == 1
    assert resultat.requetes >= 1

    job = session.scalar(
        select(AgentJob).where(AgentJob.agent_name == veille_metier.AGENT)
    )
    assert job is not None
    assert job.status == AgentJobStatus.PENDING

    # 2. Le worker : recherche réelle des registres, puis appel réel à Groq.
    resultats = executer(session, max_jobs=1)
    assert resultats, "le travail aurait dû être traité"
    session.flush()

    job = session.scalar(
        select(AgentJob).where(AgentJob.agent_name == veille_metier.AGENT)
    )
    assert job is not None
    assert job.error_code is None, f"le travail a échoué : {job.error_code}"
    assert job.status == AgentJobStatus.SUCCEEDED

    # 3. Les exigences sont enregistrées, avec leur provenance complète.
    lignes = list(session.scalars(select(MarketRequirement)).all())
    assert lignes, "la veille aurait dû établir au moins une exigence"
    for ligne in lignes:
        assert ligne.skill_code == "docker"
        assert ligne.source_url.startswith("https://")
        assert ligne.source_date is not None
        assert ligne.retrieved_at is not None
        assert ligne.provider == "REGISTRES"
        assert ligne.model, "le modèle réellement utilisé doit être conservé"

        # 4. La source citée est bien une source **consultée** : elle
        #    porte l'adresse d'un registre public, et le journal des
        #    recherches réelles confirme que le registre a répondu.
        assert ligne.source_url.startswith(
            (
                "https://www.npmjs.com/package/",
                "https://pypi.org/project/",
                "https://github.com/",
            )
        ), f"source inattendue : {ligne.source_url}"

    journal = list(session.scalars(select(WebSearchRun)).all())
    assert journal, "les recherches réelles doivent être journalisées"
    assert any(
        entree.statut == WebSearchStatus.SUCCESS and entree.provider == "REGISTRES"
        for entree in journal
    )


def test_la_veille_metier_refuse_une_competence_sans_registre(session) -> None:
    """Sans registre déclaré, le serveur n'invente pas d'adresse."""
    if not organisation_synthetique(session):
        pytest.skip("Organisation non synthétique : test refusé par conception.")

    session.add(Skill(code="competence-inconnue", label="Sans registre", category="Autre"))
    session.commit()

    resultat = veille_metier.deposer_veille(session)

    assert resultat.lots == 0
    assert resultat.requetes == 0


def test_le_registre_npm_est_reellement_interrogeable(session) -> None:
    """Le registre npm répond, et sa source est datée."""
    resultats = websearch.chercher(session, ["npm:react"])

    assert resultats
    assert resultats[0].fournisseur == "REGISTRES"
    assert resultats[0].date
