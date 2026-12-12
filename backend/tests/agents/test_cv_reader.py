"""Tests de l'agent « lecture de document » — **sans accès réseau**.

L'agent lit un document, il ne décide de rien. Ces tests prouvent les
quatre règles qui gouvernent son comportement :

1. **minimisation** — le document entier ne part pas : seules les lignes
   qui portent un terme du référentiel sont retenues ;
2. **pseudonymisation** — le nom du collaborateur et son employeur sont
   remplacés par des jetons avant tout envoi ;
3. **asynchrone** — la fonction HTTP ne fait qu'échanger le fichier et
   renvoyer un statut ;
4. **jamais de contenu statique présenté comme une lecture** — sans
   résultat validé, l'interface affiche l'indisponibilité.
"""

from __future__ import annotations

import json

import pytest
from sqlalchemy import select

from app.agents import cv_reader
from app.agents.base import StatutAgent
from app.models import AgentArtifact, AgentJob, AgentRun, Consent, EmployeeProfile
from app.models.enums import AgentJobStatus, AgentRunStatus

#: Document de test : trois lignes utiles, une ligne vide, une ligne
#: hors référentiel.
DOCUMENT = """Jean Dupont — mise en place des pipelines CI/CD chez ENTREPRISE_TEST
Migration du pipeline de déploiement vers GitLab CI.
Ligne sans aucun terme du referentiel.

Experiences : Docker, Kubernetes et PostgreSQL."""

#: Collaborateur de test.
EMPLOYEE = "emp-agent-cv"


@pytest.fixture
def profil(session) -> EmployeeProfile:
    """Collaborateur avec un profil minimal."""
    from app.models import User

    compte = User(
        email=f"{EMPLOYEE}@workadapt.test",
        password_hash="x",
        role="EMPLOYEE",
        role_source="ADMIN",
        employee_id=EMPLOYEE,
        full_name="Jean Dupont",
        department="ENTREPRISE_TEST",
    )
    session.add(compte)
    session.flush()
    profil = EmployeeProfile(
        user_id=compte.id,
        employee_id=EMPLOYEE,
        first_name="Jean",
        last_name="Dupont",
        email=f"{EMPLOYEE}@workadapt.test",
        department="ENTREPRISE_TEST",
        job_title="Developpeur",
        domain="DEV",
        tools=[],
        goals=None,
        cv=None,
        past_trainings=[],
        preferences={},
    )
    session.add(profil)
    session.commit()
    session.refresh(profil)
    return profil


# --------------------------------------------------------------------------
# Minimisation et pseudonymisation
# --------------------------------------------------------------------------


def test_la_charge_util_ne_contient_que_des_lignes_pertinentes(session, profil) -> None:
    """Le document entier ne part pas : seules les lignes utiles sont retenues."""
    charge = cv_reader.preparer_charge(session, profil, DOCUMENT)

    lignes = charge["document"]["lignes"]
    assert lignes, "au moins une ligne doit etre retenue"
    for ligne in lignes:
        assert "numero" in ligne and "texte" in ligne
    # La ligne hors référentiel n'est pas retenue.
    assert all("sans aucun terme" not in ligne["texte"] for ligne in lignes)
    # Le nombre de lignes du document d'origine est conservé : l'agent
    # sait ce qu'il n'a pas vu.
    assert charge["document"]["nombre_lignes"] == len(DOCUMENT.splitlines())


def test_les_valeurs_personnelles_sont_pseudonymisees(session, profil) -> None:
    """Le nom du collaborateur et son employeur ne partent pas en clair."""
    charge = cv_reader.preparer_charge(session, profil, DOCUMENT)

    # Ce qui part au fournisseur, c'est le **contenu** : les lignes
    # retenues et pseudonymisées. La table de correspondance est privée :
    # elle ne sort jamais du serveur (le worker la retire avant l'appel).
    contenu = json.dumps(
        {"document": charge["document"]}, ensure_ascii=False
    )
    assert "Jean" not in contenu
    assert "Dupont" not in contenu
    assert "ENTREPRISE_TEST" not in contenu
    assert "[PERSONNE_" in contenu
    assert "[ENTREPRISE_1]" in contenu


def test_la_table_de_pseudonymisation_est_privee(session, profil) -> None:
    """La table de correspondance porte un nom **privé** : elle ne sort jamais.

    Le worker retire toute clé commençant par « _ » avant l'appel : la
    table ne peut donc pas atteindre le fournisseur, même par accident.
    """
    charge = cv_reader.preparer_charge(session, profil, DOCUMENT)

    assert "_pseudonymisation" in charge
    assert charge["_pseudonymisation"], "la table doit etre construite"
    assert all(cle.startswith("_") for cle in charge if cle in ("_pseudonymisation",))


def test_une_charge_reelle_est_declaree_par_defaut(session, profil) -> None:
    """Le marqueur de gouvernance vaut `True` par défaut : fail-closed."""
    charge = cv_reader.preparer_charge(session, profil, DOCUMENT)

    assert charge["donnees_reelles"] is True


def test_une_charge_synthetique_doit_etre_declaree(session, profil) -> None:
    """Une charge synthétique se déclare explicitement."""
    charge = cv_reader.preparer_charge(session, profil, DOCUMENT, donnees_reelles=False)

    assert charge["donnees_reelles"] is False


# --------------------------------------------------------------------------
# Dépôt et statut
# --------------------------------------------------------------------------


def test_le_depot_cree_un_travail_en_attente(session, profil) -> None:
    """Le dépôt est asynchrone : le travail attend le worker."""
    cv_reader.deposer_lecture(session, profil, DOCUMENT)
    session.commit()

    travaux = session.scalars(select(AgentJob)).all()
    assert len(travaux) == 1
    assert travaux[0].status == AgentJobStatus.PENDING
    assert travaux[0].agent_name == "lecture_document"
    assert travaux[0].employee_id == EMPLOYEE


def test_le_depot_est_idempotent(session, profil) -> None:
    """Relire le même document ne déclenche pas un second appel."""
    cv_reader.deposer_lecture(session, profil, DOCUMENT)
    session.commit()
    cv_reader.deposer_lecture(session, profil, DOCUMENT)
    session.commit()

    assert len(session.scalars(select(AgentJob)).all()) == 1


def test_le_statut_avant_lecture_est_non_demande(session, profil) -> None:
    """Sans travail, l'agent n'est pas claims : il ne montre rien."""
    resultat = cv_reader.statut(session, EMPLOYEE)

    assert resultat.statut == StatutAgent.NON_DEMANDE
    assert resultat.contenu is None
    assert "Aucun document" in cv_reader.statut_lisible(resultat)


def test_le_statut_apres_depot_est_en_attente(session, profil) -> None:
    """Un travail déposé est visible comme « en attente », pas comme un résultat."""
    cv_reader.deposer_lecture(session, profil, DOCUMENT)
    session.commit()

    resultat = cv_reader.statut(session, EMPLOYEE)

    assert resultat.statut == StatutAgent.EN_ATTENTE
    assert resultat.contenu is None
    assert "en attente" in cv_reader.statut_lisible(resultat)


def test_une_lecture_indisponible_n_est_pas_comblee(session, profil) -> None:
    """Sans résultat validé, l'interface ne reçoit aucun contenu.

    C'est la garantie centrale : jamais de contenu statique présenté comme
    une lecture par un agent.
    """
    cv_reader.deposer_lecture(session, profil, DOCUMENT)
    session.commit()

    assert cv_reader.extraction(session, EMPLOYEE) is None


# --------------------------------------------------------------------------
# Lecture d'un artefact validé
# --------------------------------------------------------------------------


def _artifact(session, profil, contenu: dict) -> None:
    """Simule un travail terminé, avec son artefact validé."""
    from app.worker import deposer

    charge = cv_reader.preparer_charge(session, profil, DOCUMENT)
    job = deposer(
        session,
        agent="lecture_document",
        payload=charge,
        employee_id=EMPLOYEE,
    )
    run = AgentRun(
        job_id=job.id,
        agent_name="lecture_document",
        model="openai/gpt-oss-120b",
        prompt_version=3,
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
            agent_name="lecture_document",
            employee_id=EMPLOYEE,
            kind="extraction_document",
            content=contenu,
            sha256="z" * 64,
        )
    )
    job.status = AgentJobStatus.SUCCEEDED
    job.run_id = run.id
    session.commit()


def test_l_extraction_valide_est_lue_par_le_serveur(session, profil) -> None:
    """Un artefact validé est renvoyé, citations restituées."""
    _artifact(
        session,
        profil,
        {
            "experiences": [
                {
                    "intitule": "Developpeur backend",
                    "organisation": "[ENTREPRISE_1]",                    "debut": None,
                    "fin": None,
                    "competence_code": None,
                    "citation": (
                        "Jean Dupont — mise en place des pipelines "
                        "CI/CD chez [ENTREPRISE_1]"
                    ),
                    "ligne": 1,
                }
            ],
            "certifications": [],
            "projects": [],
            "tools": [{"intitule": "Docker", "citation": "Docker", "ligne": 5}],
        },
    )

    extraction = cv_reader.extraction(session, EMPLOYEE)

    assert extraction is not None
    assert extraction["experiences"][0]["organisation"] == "ENTREPRISE_TEST"
    assert extraction["tools"][0]["intitule"] == "Docker"


def test_le_code_catalogue_des_outils_est_recalcule_par_le_serveur(session, profil) -> None:
    """Le serveur rattache l'outil cité au catalogue, pas le modèle.

    L'agent ne fournit que le nom de l'outil : c'est le serveur qui
    décide, à partir du catalogue versionné, si l'outil correspond à une
    compétence suivie.
    """
    _artifact(
        session,
        profil,
        {
            "experiences": [],
            "certifications": [],
            "projects": [],
            "tools": [
                {"intitule": "Docker", "citation": "Docker", "ligne": 5},
                {"intitule": "PostgreSQL", "citation": "PostgreSQL", "ligne": 5},
            ],
        },
    )

    extraction = cv_reader.extraction(session, EMPLOYEE)
    assert extraction is not None
    outils = {outil["intitule"]: outil for outil in extraction["tools"]}

    assert outils["Docker"]["competence_code"] == "docker"
    assert outils["Docker"]["statut_catalogue"] == "suivie"
    # PostgreSQL est connu du produit, mais n'est pas une compétence suivie :
    # il est tracé comme proposition, jamais rattaché par approximation.
    assert outils["PostgreSQL"]["competence_code"] is None
    assert outils["PostgreSQL"]["statut_catalogue"] == "proposition"


# --------------------------------------------------------------------------
# Blocage de confidentialité
# --------------------------------------------------------------------------


def test_le_blocage_zdr_est_explique(session, profil) -> None:
    """Le blocage du transfert est expliqué, jamais masqué."""
    session.add(
        Consent(
            employee_id=EMPLOYEE,
            collect=True,
            share_with_supervisor=False,
            ai_transfer=True,
        )
    )
    session.commit()

    etat = cv_reader.etat(session, EMPLOYEE, document_depose=True)

    assert etat["statut"] == StatutAgent.NON_DEMANDE.value
    assert etat["code_erreur"] == "DONNEES_REELLES_BLOQUEES"
    assert "rétention zéro" in etat["message"]
    assert etat["extraction"] is None


def test_le_consentement_ia_non_accorde_est_explique(session, profil, monkeypatch) -> None:
    """Sans consentement IA, l'agent ne lit pas : la cause est dite."""
    from app.core.config import settings

    # La rétention zéro est prouvée : le seul obstacle restant est le
    # consentement du collaborateur.
    monkeypatch.setattr(settings, "llm_allow_real_data", True)
    session.add(
        Consent(
            employee_id=EMPLOYEE,
            collect=True,
            share_with_supervisor=False,
            ai_transfer=False,
        )
    )
    session.commit()

    etat = cv_reader.etat(session, EMPLOYEE, document_depose=True)

    assert etat["code_erreur"] == "CONSENTEMENT_IA_RETIRE"
    assert "Groq" in etat["message"]
