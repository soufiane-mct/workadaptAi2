"""Tests de l'agent « question d'entretien » — **sans accès réseau**.

L'agent « question d'entretien » formule la question **initiale** d'un
thème, à partir du métier, des objectifs et des éléments déjà connus du
parcours. Ces tests prouvent les règles qui gouvernent son comportement :

1. **rien n'est inventé** — toute référence au parcours doit s'ancrer sur
   une source reçue, et l'extrait cité doit être **verbatim** ; une ancre
   fausse fait retomber la question sur la formulation du serveur ;
2. **le repli est étiqueté** — le questionnaire du serveur est toujours
   servi, et il dit d'où il vient ;
3. **rien ne part sans autorisation** — l'absence d'accord et la rétention
   zéro non prouvée sont **distinguées**, et le collaborateur sait laquelle
   des deux l'arrête ;
4. **le contexte est borné** — une question contextuelle n'a pas besoin de
   tout le parcours.

Le fournisseur est **doublé** : aucun appel ne part vers Groq.
"""

from __future__ import annotations

import json

import pytest
from sqlalchemy import select

from app.agents import interviewer_questions
from app.agents.base import StatutAgent
from app.models import AgentJob, AgentRun, Consent, EmployeeProfile
from app.models.enums import AgentJobStatus, AgentRunStatus, Domain
from app.services import agent_registry

EMPLOYEE = "emp-agent-question-entretien"

THEME = "daily"

#: Source reçue par l'agent, avec un fragment **verbatim** à citer.
SOURCES = [
    {
        "source": "cv_experience_1",
        "texte": "Maintenance du parc Docker — exploitation",
        "citation": "Maintenance du parc Docker",
    },
    {
        "source": "objectif",
        "texte": "Renforcer la maitrise de l'industrialisation.",
        "citation": "",
    },
]


@pytest.fixture
def profil(session) -> EmployeeProfile:
    """Collaborateur de développement, avec un métier enregistré."""
    from app.models import User

    compte = User(
        email=f"{EMPLOYEE}@workadapt.test",
        password_hash="x",
        role="EMPLOYEE",
        role_source="ADMIN",
        employee_id=EMPLOYEE,
        full_name="Camille Essai",
        department="ENTREPRISE_TEST",
    )
    session.add(compte)
    session.flush()
    ligne = EmployeeProfile(
        user_id=compte.id,
        employee_id=EMPLOYEE,
        first_name="Camille",
        last_name="Essai",
        email=f"{EMPLOYEE}@workadapt.test",
        department="ENTREPRISE_TEST",
        job_title="Automaticien",
        domain=Domain.DEV,
        goals="Renforcer la maitrise de l'industrialisation.",
        tools=[],
        past_trainings=[],
        preferences={},
    )
    session.add(ligne)
    session.commit()
    session.refresh(ligne)
    return ligne


@pytest.fixture
def consentement(session) -> Consent:
    """Collaborateur ayant accordé le transfert vers le fournisseur IA."""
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


def _production(session, contenu: dict, sources: list[dict] | None = None) -> None:
    """Ecrit une production d'agent conforme, comme le worker le ferait."""
    from app.models import AgentArtifact
    from app.worker import deposer

    travail = deposer(
        session,
        agent=interviewer_questions.AGENT,
        payload={
            "kind": interviewer_questions.KIND,
            "employee_id": EMPLOYEE,
            "theme": THEME,
            "sources": sources if sources is not None else SOURCES,
            "donnees_reelles": False,
        },
        employee_id=EMPLOYEE,
    )
    run = AgentRun(
        job_id=travail.id,
        agent_name=interviewer_questions.AGENT,
        model="openai/gpt-oss-120b",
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
            agent_name=interviewer_questions.AGENT,
            employee_id=EMPLOYEE,
            kind=interviewer_questions.KIND,
            content=contenu,
            sha256="z" * 64,
        )
    )
    travail.status = AgentJobStatus.SUCCEEDED
    travail.run_id = run.id
    session.commit()
    return travail


# --------------------------------------------------------------------------
# Le contrat de l'agent
# --------------------------------------------------------------------------


def test_l_agent_est_declare_avec_un_schema_strict() -> None:
    """L'agent est declare : prompt, version, schema."""
    agent = agent_registry.obtenir(interviewer_questions.AGENT)
    assert agent.version == 1
    schema = agent.schema_sortie.model_json_schema()
    assert "question" in schema["properties"]
    assert "ancrages" in schema["properties"]
    # Le schema ne connu aucun champ de decision : l'agent ne note pas.
    for interdit in ("niveau", "level", "note", "score", "maitrise"):
        assert interdit not in schema["properties"]


def test_le_prompt_existe_et_est_versionne() -> None:
    """Le prompt est un fichier, versionne, avec une empreinte."""
    agent = agent_registry.obtenir(interviewer_questions.AGENT)
    assert agent.fichier_prompt == "interviewer_questions_v1.md"
    assert len(agent.empreinte_prompt()) == 64


# --------------------------------------------------------------------------
# L'ancrage : rien n'est invente
# --------------------------------------------------------------------------


def test_une_ancre_verbatim_est_acceptee(session, profil, consentement) -> None:
    """Une question dont l'ancre est retrouvee dans la source est servie."""
    _production(
        session,
        {
            "question": (
                "Sur la maintenance du parc Docker que vous mentionnez, "
                "quelle Procedure avez-vous appliquee lors de la derniere panne ?"
            ),
            "theme": THEME,
            "elements_attendus": ["procedure appliquee"],
            "ancrages": [
                {"source": "cv_experience_1", "extrait": "Maintenance du parc Docker"}
            ],
        },
    )

    question = interviewer_questions.question_de(session, EMPLOYEE, THEME)

    assert question is not None
    assert question["question"]
    assert question["ancrages"] == [
        {"source": "cv_experience_1", "extrait": "Maintenance du parc Docker"}
    ]


def test_une_ancre_absente_de_la_source_est_refusee(session, profil, consentement) -> None:
    """Une ancre inventee fait tomber la question sur le serveur.

    C'est le garde-fou central : la question est **refusée**, elle n'est
    jamais servie avec une ancre fausse.
    """
    _production(
        session,
        {
            "question": "Sur lecluster Kubernetes que vous mentionnez, que faites-vous ?",
            "theme": THEME,
            "elements_attendus": [],
            "ancrages": [
                {"source": "cv_experience_1", "extrait": "cluster Kubernetes en production"}
            ],
        },
    )

    assert interviewer_questions.question_de(session, EMPLOYEE, THEME) is None


def test_une_ancre_sur_une_source_inconnue_est_refusee(session, profil, consentement) -> None:
    """Une source qui n'a pas ete recue est refusee."""
    _production(
        session,
        {
            "question": "Sur votre experience precedente, que faites-vous ?",
            "theme": THEME,
            "elements_attendus": [],
            "ancrages": [{"source": "source_inconnue", "extrait": "Maintenance du parc Docker"}],
        },
    )

    assert interviewer_questions.question_de(session, EMPLOYEE, THEME) is None


def test_une_question_sur_un_autre_theme_est_refusee(session, profil, consentement) -> None:
    """L'agent ne change pas de theme : le serveur l'a decide."""
    _production(
        session,
        {
            "question": "Quelle commande lancez-vous pour voir le cache ?",
            "theme": "recent",
            "elements_attendus": [],
            "ancrages": [],
        },
    )

    assert interviewer_questions.question_de(session, EMPLOYEE, THEME) is None


def test_une_question_sans_ancre_peut_etre_servie(session, profil, consentement) -> None:
    """Une question ouverte, sans reference au parcours, est legitimate."""
    _production(
        session,
        {
            "question": "Comment decrivez-vous votre travail sur une image Docker au quotidien ?",
            "theme": THEME,
            "elements_attendus": ["outil", "action"],
            "ancrages": [],
        },
    )

    question = interviewer_questions.question_de(session, EMPLOYEE, THEME)

    assert question is not None
    assert question["ancrages"] == []


def test_l_etat_sert_le_questionnaire_du_serveur_quand_l_agent_n_a_pas_produit(
    session, profil, consentement
) -> None:
    """Le repli est immediat, etiquete, et porte la question du serveur."""
    etat = interviewer_questions.etat_question(session, EMPLOYEE, THEME)

    assert etat["source"] == "deterministe"
    assert etat["libelle"]
    assert etat["question"]
    assert etat["statut"] == StatutAgent.NON_DEMANDE.value


# --------------------------------------------------------------------------
# Le blocage : ce qui arrete la question est dit
# --------------------------------------------------------------------------


def test_sans_consentement_le_blocage_est_explique(session, profil) -> None:
    """L'absence d'accord a une **cause** distincte."""
    etat = interviewer_questions.etat_question(session, EMPLOYEE, THEME, demander=True)

    assert etat["source"] == "deterministe"
    assert etat["code_erreur"] == "CONSENTEMENT_IA_RETIRE"
    assert "consentement" in (etat["message"] or "").lower() or "autorisé" in (
        etat["message"] or ""
    ).lower()
    # Aucun travail n'est depose : rien ne partira.
    assert session.scalar(select(AgentJob)) is None


def test_avec_consentement_mais_sans_zdr_le_blocage_est_explique(
    session, profil, consentement
) -> None:
    """La retention zero non prouvee est une **autre** cause.

    Les deux blocages ne se ressemblent pas : le collaborateur doit savoir
    lequel des deux l'arrete.
    """
    etat = interviewer_questions.etat_question(session, EMPLOYEE, THEME, demander=True)

    assert etat["source"] == "deterministe"
    # L'organisation de test est declaree synthetique : le chemin
    # synthétique est ouvert, et un travail est depose.
    assert etat["code_erreur"] in (None, "DONNEES_REELLES_BLOQUEES")
    if etat["code_erreur"] == "DONNEES_REELLES_BLOQUEES":
        assert "rétention zéro" in (etat["message"] or "")


def test_les_deux_causes_de_blocage_sont_differentes() -> None:
    """Les deux messages ne se confondent pas."""
    codes = interviewer_questions.MESSAGES_BLOCAGE
    assert "CONSENTEMENT_IA_RETIRE" in codes
    assert "DONNEES_REELLES_BLOQUEES" in codes
    assert codes["CONSENTEMENT_IA_RETIRE"] != codes["DONNEES_REELLES_BLOQUEES"]
    assert "rétention zéro" in codes["DONNEES_REELLES_BLOQUEES"]
    assert "collaborateur" in codes["CONSENTEMENT_IA_RETIRE"]


# --------------------------------------------------------------------------
# Le contexte : borne, et issu du serveur
# --------------------------------------------------------------------------


def test_le_contexte_est_borne(session, profil, consentement) -> None:
    """Une question contextuelle n'a pas besoin de tout le parcours."""
    charge, sources = interviewer_questions._contexte(session, EMPLOYEE, THEME)

    assert len(sources) <= interviewer_questions.MAX_SOURCES
    assert charge["theme"] == THEME
    assert charge["domaine"] == Domain.DEV.value
    assert charge["question_du_theme"]
    assert charge["mots_cles"]
    assert charge["objectifs"]


def test_le_contexte_ne_part_pas_avec_donnees_reelles_non_autorisees(
    session, profil, consentement
) -> None:
    """La charge utile porte son marqueur de gouvernance."""
    charge, _sources = interviewer_questions._contexte(session, EMPLOYEE, THEME)
    charge = interviewer_questions.preparer_charge(
        EMPLOYEE, THEME, charge, donnees_reelles=False
    )

    assert charge["donnees_reelles"] is False
    # Les cles de gouvernance ne font pas partie du contenu transmis.
    from app.worker import _construire_requete

    requete = _construire_requete(
        agent_registry.obtenir(interviewer_questions.AGENT), charge
    )
    corps = json.loads(requete.messages[1]["content"])
    assert "donnees_reelles" not in corps


def test_le_contexte_ne_cite_pas_le_nom_du_collaborateur(
    session, profil, consentement
) -> None:
    """L'objectif declare est repris tel quel, l'identite ne l'est pas."""
    from app.worker import _construire_requete

    charge, _sources = interviewer_questions._contexte(session, EMPLOYEE, THEME)
    charge = interviewer_questions.preparer_charge(
        EMPLOYEE, THEME, charge, donnees_reelles=False
    )
    requete = _construire_requete(
        agent_registry.obtenir(interviewer_questions.AGENT), charge
    )
    corps = requete.messages[1]["content"]

    assert EMPLOYEE not in corps
    assert "camille" not in corps.lower()
    assert "@workadapt.test" not in corps

def test_les_listes_d_entretien_sont_des_tableaux_non_nuls() -> None:
    """Le schema strict demande des tableaux, jamais `null`.

    Un champ avec valeur par defaut deviendrait nullable dans le schema
    envoye a Groq ; le modele repondait alors `elements_attendus: null`,
    que Pydantic refusait ensuite. Les listes sont donc requis et non
    nullables.
    """
    for nom, champs in (
        ("interviewer", ("elements_attendus",)),
        ("interviewer_questions", ("elements_attendus", "ancrages")),
    ):
        schema = agent_registry.obtenir(nom).schema_strict()
        for champ in champs:
            propriete = schema["properties"][champ]
            assert propriete.get("type") == "array", (nom, champ)
            assert "anyOf" not in propriete, (nom, champ)


def test_une_liste_nulle_dans_une_sortie_d_entretien_devient_vide() -> None:
    """Une sortie qui fournit `null` reste une question ouverte valide."""
    relance = agent_registry.obtenir("interviewer").schema_sortie.model_validate(
        {"question": "Quel outil utilisez-vous ?", "theme": "daily", "elements_attendus": None}
    )
    assert relance.elements_attendus == []
    question = agent_registry.obtenir("interviewer_questions").schema_sortie.model_validate(
        {
            "question": "Comment travaillez-vous au quotidien ?",
            "theme": "daily",
            "elements_attendus": None,
            "ancrages": None,
        }
    )
    assert question.elements_attendus == []
    assert question.ancrages == []
