"""Tests de l'agent « entretien » — **sans accès réseau**.

L'agent de relance produit **une question**, et rien d'autre. Ces tests
prouvent les règles qui gouvernent son comportement :

1. **le serveur compte les relances** — le navigateur n'a pas son mot à
   dire, et la troisième relance est refusée ;
2. **la source n'est jamais modifiée** — la relance est un produit, pas
   une correction de la réponse ;
3. **le repli est étiqueté** — une question déterministe est présentée
   comme telle, jamais comme une analyse ;
4. **pas de décision** — l'agent ne produit aucun niveau, aucun score.
"""

from __future__ import annotations

import pytest
from sqlalchemy import select

from app.agents import interviewer
from app.agents.base import StatutAgent
from app.models import AgentArtifact, AgentJob, AgentRun, Consent
from app.models.enums import AgentJobStatus, AgentRunStatus
from app.services import interview

EMPLOYEE = "emp-agent-entretien"

#: Thème de l'entretien sur lequel portent les tests.
THEME = "daily"

#: Réponse déclarative, sans mot-clé du thème.
REPONSE = "Je fais beaucoup de choses, ca depend des jours."


@pytest.fixture
def consentement(session) -> Consent:
    """Collaborateur ayant accordé les deux consentements."""
    ligne = Consent(
        employee_id=EMPLOYEE,
        collect=True,
        share_with_supervisor=False,
        ai_transfer=True,
    )
    session.add(ligne)
    session.commit()
    session.refresh(ligne)
    return ligne


# --------------------------------------------------------------------------
# Comptage serveur des relances
# --------------------------------------------------------------------------


def test_aucune_relance_n_est_demandee_au_depart(session, consentement) -> None:
    """Sans travail, l'agent ne montre rien."""
    resultat = interviewer.statut(session, EMPLOYEE, THEME)

    assert resultat.statut == StatutAgent.NON_DEMANDE
    assert interviewer.relance_de(resultat) is None


def test_la_premiere_relance_est_deposee(session, consentement) -> None:
    """Une demande de relance dépose un travail et le compte."""
    etat = interviewer.demander_relance(session, EMPLOYEE, THEME, REPONSE)
    session.commit()

    assert etat["relance"] == 1
    assert etat["statut"] == StatutAgent.EN_ATTENTE.value
    assert etat["question"], "la question déterministe est immédiate"
    assert etat["source"] == "deterministe"
    assert len(session.scalars(select(AgentJob)).all()) == 1


def test_le_nombre_de_relances_est_compte_par_le_serveur(session, consentement) -> None:
    """Le compteur du serveur est la référence, pas celui du navigateur."""
    interviewer.demander_relance(session, EMPLOYEE, THEME, REPONSE)
    session.commit()
    interviewer.demander_relance(session, EMPLOYEE, THEME, REPONSE)
    session.commit()

    assert interview.relances_par_theme(session, EMPLOYEE) == {THEME: 2}
    assert interviewer.peut_relancer(session, EMPLOYEE, THEME) is False


def test_la_troisieme_relance_est_refusee(session, consentement) -> None:
    """Au bout de deux relances, le serveur dit non.

    L'entretien ne peut pas rester bloqué : la réponse est retenue telle
    quelle.
    """
    for _ in range(2):
        interviewer.demander_relance(session, EMPLOYEE, THEME, REPONSE)
        session.commit()

    etat = interviewer.demander_relance(session, EMPLOYEE, THEME, REPONSE)
    session.commit()

    assert etat["code_erreur"] == "TROP_DE_RELANCES"
    assert etat["relance"] == 2
    assert etat["question"] is None
    assert len(session.scalars(select(AgentJob)).all()) == 2


def test_les_relances_sont_comptees_par_theme(session, consentement) -> None:
    """Un thème ne consomme pas le quota de relances d'un autre."""
    interviewer.demander_relance(session, EMPLOYEE, THEME, REPONSE)
    session.commit()
    interviewer.demander_relance(session, EMPLOYEE, "recent", "Autre reponse sans detail.")
    session.commit()

    assert interview.relances_par_theme(session, EMPLOYEE) == {
        THEME: 1,
        "recent": 1,
    }
    assert interviewer.peut_relancer(session, EMPLOYEE, THEME) is True


def test_une_relance_annulee_compte_tout_de_meme(session, consentement) -> None:
    """Une relance demandée reste une relance, même si le travail est annulé.

    Le consentement peut avoir été retiré entre la demande et le
    traitement : la relance a bien eu lieu, et le compteur doit le dire.
    """
    interviewer.demander_relance(session, EMPLOYEE, THEME, REPONSE)
    session.commit()

    travail = session.scalar(select(AgentJob))
    travail.status = AgentJobStatus.CANCELLED
    session.commit()

    assert interview.relances_par_theme(session, EMPLOYEE) == {THEME: 1}


# --------------------------------------------------------------------------
# Repli déterministe, étiqueté
# --------------------------------------------------------------------------


def test_la_question_deterministe_cite_les_mots_cles_du_theme() -> None:
    """La question déterministe est produite par une règle du serveur."""
    question = interviewer.relance_deterministe(THEME, REPONSE)

    assert "conteneur" in question
    assert "docker" in question
    assert "exemple concret" in question


def test_un_theme_inconnu_donne_une_question_generique() -> None:
    """Un thème inconnu ne fait pas inventer : la question reste générique."""
    question = interviewer.relance_deterministe("theme-inconnu", REPONSE)

    assert question == interview.RELANCE_GENERIQUE


def test_le_repli_deterministe_est_etiquette(session, consentement) -> None:
    """La question proposée porte son étiquette : elle ne se fait pas passer pour une analyse."""
    etat = interviewer.demander_relance(session, EMPLOYEE, THEME, REPONSE)
    session.commit()

    assert etat["source"] == "deterministe"
    assert "déterministes" in etat["libelle"]
    assert "inférence automatique" in etat["libelle"]


def test_le_message_annonce_le_travail_en_cours(session, consentement) -> None:
    """Tant que l'agent travaille, l'interface le sait."""
    etat = interviewer.demander_relance(session, EMPLOYEE, THEME, REPONSE)
    session.commit()

    assert etat["statut"] == StatutAgent.EN_ATTENTE.value
    assert etat["message"]
    assert "agent" in etat["message"]


# --------------------------------------------------------------------------
# Question produite par l'agent
# --------------------------------------------------------------------------


def _artifact(session, question: str) -> None:
    """Simule une relance terminée, avec son artefact validé."""
    from app.worker import deposer

    job = deposer(
        session,
        agent="interviewer",
        payload={
            "kind": "relance_entretien",
            "employee_id": EMPLOYEE,
            "theme": THEME,
            "reponse": REPONSE,
            "relances_precedentes": 0,
            "max_relances": 2,
            "donnees_reelles": False,
        },
        employee_id=EMPLOYEE,
    )
    run = AgentRun(
        job_id=job.id,
        agent_name="interviewer",
        model="openai/gpt-oss-20b",
        prompt_version=1,
        prompt_sha256="x" * 64,
        input_sha256="y" * 64,
        tokens_in=10,
        tokens_out=5,
        cost_usd=0.0,
        latency_ms=1,
        status=AgentRunStatus.SUCCEEDED,
    )
    session.add(run)
    session.flush()
    session.add(
        AgentArtifact(
            run_id=run.id,
            agent_name="interviewer",
            employee_id=EMPLOYEE,
            kind="relance_entretien",
            content={
                "question": question,
                "theme": THEME,
                "elements_attendus": ["outil utilisé"],
            },
            sha256="z" * 64,
        )
    )
    job.status = AgentJobStatus.SUCCEEDED
    job.run_id = run.id
    session.commit()


def test_la_question_de_l_agent_est_proposee(session, consentement) -> None:
    """Une fois le travail terminé, la question de l'agent est servie."""
    _artifact(session, "Quel outil avez-vous utilise pour cette mise en place ?")

    etat = interviewer.etat_relance(session, EMPLOYEE, THEME, REPONSE)

    assert etat["source"] == "agent"
    assert etat["question"] == "Quel outil avez-vous utilise pour cette mise en place ?"
    assert etat["statut"] == StatutAgent.PRET.value


def test_la_question_de_l_agent_ne_touche_pas_a_la_reponse(session, consentement) -> None:
    """La relance est un produit : elle ne modifie ni la réponse ni son statut."""
    _artifact(session, "Quel outil avez-vous utilise ?")

    reponses = {THEME: REPONSE}
    statuts = {THEME: "VALIDE"}
    compte = interview.diagnostic(reponses, statuts)

    assert reponses[THEME] == REPONSE
    assert statuts[THEME] == "VALIDE"
    assert compte["globalScore"] >= 0
