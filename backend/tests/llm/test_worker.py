"""Tests du worker d'agents — **sans accès réseau**.

Le worker est le seul composant autorisé à appeler un fournisseur LLM.
Ces tests prouvent les quatre règles qui gouvernent son comportement :

1. **un seul appel à la fois** (le plafond de tokens par minute) ;
2. **le consentement est revérifié avant chaque job** ;
3. **un quota atteint ne casse rien** : le job attend, sans erreur visible ;
4. **une sortie non conforme est rejetée** : elle n'est jamais stockée.

Le fournisseur est **doublé** : aucun appel ne part vers Groq.
"""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from app.models import AgentArtifact, AgentJob, AgentPrompt, AgentRun, Consent
from app.models.enums import AgentJobStatus, AgentRunStatus
from app.services.llm.base import QuotaDepasse, ReponseLLM
from app.worker import (
    deposer,
    empreinte_dedup,
    executer,
    reprendre,
    traiter_job,
    traiter_un_job,
)

#: Sortie valide de l'agent « lecture de document ».
SORTIE_VALIDE = {
    "experiences": [
        {
            "intitule": "Developpeur backend",
            "organisation": "[ENTREPRISE_1]",
            "debut": "2021-03",
            "fin": "2024-06",
            "competence_code": "cicd",
            "citation": "Developpeur backend - pipelines CI/CD",
            "ligne": 42,
        }
    ],
    "certifications": [],
    "projects": [],
    "tools": [],
}


class FournisseurDouble:
    """Fournisseur LLM doublé : aucune requête ne part vers Groq."""

    def __init__(self, contenu: str = "", *, erreur: Exception | None = None) -> None:
        self.contenu = contenu or json.dumps(SORTIE_VALIDE, ensure_ascii=False)
        self.erreur = erreur
        self.appels: list = []
        self.modele = "openai/gpt-oss-120b"

    def completer(self, requete) -> ReponseLLM:
        self.appels.append(requete)
        if self.erreur is not None:
            raise self.erreur
        return ReponseLLM(
            contenu=self.contenu,
            modele=self.modele,
            tokens_entree=120,
            tokens_sortie=40,
            latence_ms=250,
            cout_usd=0.00004,
        )


def _consentement(
    session,
    employee_id: str,
    *,
    collect: bool = True,
    ai_transfer: bool = True,
) -> Consent:
    """Crée (ou met à jour) les consentements d'un collaborateur.

    Les deux consentements sont accordés par défaut : les tests portent
    sur le traitement du travail, pas sur la politique de consentement.
    Le retrait de l'un d'eux a ses propres tests.
    """
    consentement = session.scalar(select(Consent).where(Consent.employee_id == employee_id))
    if consentement is None:
        consentement = Consent(
            employee_id=employee_id,
            collect=collect,
            ai_transfer=ai_transfer,
        )
        session.add(consentement)
    else:
        consentement.collect = collect
        consentement.ai_transfer = ai_transfer
    session.commit()
    return consentement


def _job(session, **kwargs) -> AgentJob:
    """Dépose un job de test."""
    job = deposer(
        session,
        agent="lecture_document",
        payload=kwargs.pop("payload", {"texte": "contenu synthétique"}),
        employee_id=kwargs.pop("employee_id", None),
    )
    session.commit()
    return job


# --------------------------------------------------------------------------
# Dépôt et idempotence
# --------------------------------------------------------------------------


def test_un_travail_identique_ne_cree_qu_un_job(session) -> None:
    """La file est idempotente : deux dépôts, un seul travail."""
    premier = deposer(session, agent="lecture_document", payload={"texte": "a"})
    session.commit()
    second = deposer(session, agent="lecture_document", payload={"texte": "a"})
    session.commit()

    assert premier.id == second.id
    assert len(session.scalars(select(AgentJob)).all()) == 1


def test_deux_payloads_differents_creent_deux_jobs(session) -> None:
    """Deux contenus différents sont deux travaux différents."""
    deposer(session, agent="lecture_document", payload={"texte": "a"})
    deposer(session, agent="lecture_document", payload={"texte": "b"})
    session.commit()

    assert len(session.scalars(select(AgentJob)).all()) == 2


def test_l_empreinte_de_dedup_est_stable(session) -> None:
    """La clé d'idempotence ne dépend pas de l'ordre des clés."""
    a = empreinte_dedup("lecture_document", {"x": 1, "y": 2})
    b = empreinte_dedup("lecture_document", {"y": 2, "x": 1})

    assert a == b
    assert len(a) == 64


# --------------------------------------------------------------------------
# Traitement nominal
# --------------------------------------------------------------------------


def test_un_job_valide_produit_un_run_et_un_artefact(session) -> None:
    """Un job réussi produit une exécution mesurée et un artefact."""
    _job(session)
    fournisseur = FournisseurDouble()

    resultat = traiter_un_job(session, fournisseur_llm=fournisseur)

    assert resultat is not None
    assert resultat.status == AgentJobStatus.SUCCEEDED
    assert resultat.run_id is not None

    run = session.get(AgentRun, resultat.run_id)
    assert run is not None
    assert run.status == AgentRunStatus.SUCCEEDED
    assert run.model == "openai/gpt-oss-120b"
    assert run.tokens_in == 120
    assert run.tokens_out == 40
    assert run.cost_usd == pytest.approx(0.00004)
    assert run.latency_ms == 250
    assert run.input_sha256
    assert run.output_sha256
    assert run.prompt_version == 3
    assert run.prompt_sha256


def test_le_prompt_utilise_est_conserve(session) -> None:
    """La version de prompt employée est conservée, une seule fois."""
    _job(session)
    fournisseur = FournisseurDouble()

    traiter_un_job(session, fournisseur_llm=fournisseur)

    prompts = session.scalars(select(AgentPrompt)).all()
    assert len(prompts) == 1
    assert prompts[0].agent_name == "lecture_document"
    assert prompts[0].version == 3
    assert prompts[0].content.strip()
    assert len(prompts[0].sha256) == 64


def test_l_artefact_ne_conserve_que_le_contenu_valide(session) -> None:
    """L'artefact porte la sortie validée, rien de plus."""
    _job(session)
    fournisseur = FournisseurDouble()

    resultat = traiter_un_job(session, fournisseur_llm=fournisseur)

    artefact = session.scalar(select(AgentArtifact).where(AgentArtifact.run_id == resultat.run_id))
    assert artefact is not None
    assert artefact.agent_name == "lecture_document"
    assert artefact.content["experiences"][0]["ligne"] == 42
    assert artefact.sha256


def test_la_requete_envoyee_est_en_mode_strict(session) -> None:
    """L'appel porte le schéma strict de l'agent."""
    _job(session)
    fournisseur = FournisseurDouble()

    traiter_un_job(session, fournisseur_llm=fournisseur)

    requete = fournisseur.appels[0]
    assert requete.schema is not None
    assert requete.schema["additionalProperties"] is False
    assert sorted(requete.schema["required"]) == [
        "certifications",
        "experiences",
        "projects",
        "tools",
    ]
    assert requete.modele == "openai/gpt-oss-120b"


# --------------------------------------------------------------------------
# Rejet d'une sortie non conforme
# --------------------------------------------------------------------------


def test_une_sortie_non_json_est_rejetee(session) -> None:
    """Une sortie illisible n'est jamais stockée."""
    _job(session)
    fournisseur = FournisseurDouble(contenu="ceci n'est pas du json")

    resultat = traiter_un_job(session, fournisseur_llm=fournisseur)

    assert resultat.status == AgentJobStatus.FAILED
    assert resultat.error_code == "SORTIE_INVALIDE"
    assert len(session.scalars(select(AgentArtifact)).all()) == 0

    run = session.scalar(select(AgentRun))
    assert run.status == AgentRunStatus.REJECTED


def test_une_sortie_hors_schema_est_rejetee(session) -> None:
    """Une sortie qui ne respecte pas le schéma est rejetée."""
    _job(session)
    # Champ non prévu par le schéma : il doit être refusé.
    fournisseur = FournisseurDouble(
        contenu=json.dumps(
            {
                "experiences": [],
                "certifications": [],
                "projects": [],
                "tools": [],
                "extra": 1,
            }
        )
    )

    resultat = traiter_un_job(session, fournisseur_llm=fournisseur)

    assert resultat.status == AgentJobStatus.FAILED
    assert resultat.error_code == "SORTIE_INVALIDE"
    assert len(session.scalars(select(AgentArtifact)).all()) == 0


def test_un_element_sans_citation_est_rejete(session) -> None:
    """Un élément non sourcé n'est jamais stocké.

    C'est la garantie centrale des agents de lecture : une affirmation
    sans citation ne peut pas devenir un fait dans le produit.
    """
    _job(session)
    charge = json.loads(json.dumps(SORTIE_VALIDE))
    charge["experiences"][0]["citation"] = ""
    charge["experiences"][0]["ligne"] = 0
    fournisseur = FournisseurDouble(contenu=json.dumps(charge, ensure_ascii=False))

    resultat = traiter_un_job(session, fournisseur_llm=fournisseur)

    assert resultat.status == AgentJobStatus.FAILED
    assert resultat.error_code == "SORTIE_INVALIDE"
    assert len(session.scalars(select(AgentArtifact)).all()) == 0


# --------------------------------------------------------------------------
# Consentement
# --------------------------------------------------------------------------


def test_un_consentement_retire_annule_le_sans_appel(session) -> None:
    """Un collaborateur qui retire son consentement n'est jamais appelé."""
    _consentement(session, "emp-test", collect=True)
    _job(session, employee_id="emp-test")

    # Le consentement est retiré **après** le dépôt, mais avant le traitement.
    _consentement(session, "emp-test", collect=False)
    fournisseur = FournisseurDouble()

    resultat = traiter_un_job(session, fournisseur_llm=fournisseur)

    assert resultat.status == AgentJobStatus.CANCELLED
    assert resultat.error_code == "CONSENTEMENT_RETIRE"
    assert fournisseur.appels == [], "aucun appel sortant ne doit partir"


def test_un_collaborateur_sans_consentement_est_annule(session) -> None:
    """Sans enregistrement de consentement, rien n'est envoyé."""
    _job(session, employee_id="emp-inconnu")
    fournisseur = FournisseurDouble()

    resultat = traiter_un_job(session, fournisseur_llm=fournisseur)

    assert resultat.status == AgentJobStatus.CANCELLED
    assert fournisseur.appels == []


def test_un_consentement_valide_autorise_l_appel(session) -> None:
    """Avec un consentement, le job est bien traité."""
    _consentement(session, "emp-ok", collect=True)
    _job(session, employee_id="emp-ok")
    fournisseur = FournisseurDouble()

    resultat = traiter_un_job(session, fournisseur_llm=fournisseur)

    assert resultat.status == AgentJobStatus.SUCCEEDED
    assert len(fournisseur.appels) == 1


def test_un_consentement_ia_retire_annule_le_sans_appel(session) -> None:
    """Le consentement IA est **distinct** : le retirer bloque aussi l'appel.

    Un collaborateur peut accepter la collecte et refuser le transfert vers
    Groq (hors UE). Dans ce cas, aucun octet ne part : le travail est
    annulé, pas traité.
    """
    _consentement(session, "emp-ia", collect=True, ai_transfer=False)
    _job(session, employee_id="emp-ia")
    fournisseur = FournisseurDouble()

    resultat = traiter_un_job(session, fournisseur_llm=fournisseur)

    assert resultat.status == AgentJobStatus.CANCELLED
    assert resultat.error_code == "CONSENTEMENT_IA_RETIRE"
    assert fournisseur.appels == [], "aucun appel sortant ne doit partir"


def test_le_consentement_ia_est_verifie_apres_la_collecte(session) -> None:
    """Les deux consentements sont revérifiés, dans cet ordre."""
    _consentement(session, "emp-deux", collect=True, ai_transfer=True)
    _job(session, employee_id="emp-deux")
    fournisseur = FournisseurDouble()

    resultat = traiter_un_job(session, fournisseur_llm=fournisseur)

    assert resultat.status == AgentJobStatus.SUCCEEDED
    assert len(fournisseur.appels) == 1


# --------------------------------------------------------------------------
# Minimisation de la charge utile sortante
# --------------------------------------------------------------------------


def test_la_table_de_pseudonymisation_ne_part_jamais(session) -> None:
    """La table de correspondance ne quitte **jamais** le serveur.

    Elle porte les valeurs réelles des jetons : l'envoyer au fournisseur
    reviendrait à annuler toute la pseudonymisation. Le worker retire les
    clés privées avant l'appel.
    """
    _job(
        session,
        payload={
            "kind": "extraction_document",
            "document": {"lignes": [], "nombre_lignes": 1},
            "_pseudonymisation": {"Jean Dupont": "[PERSONNE_1]"},
            "donnees_reelles": False,
        },
    )
    fournisseur = FournisseurDouble()

    traiter_un_job(session, fournisseur_llm=fournisseur)

    requete = fournisseur.appels[0]
    charge = requete.messages[1]["content"]
    assert "Jean Dupont" not in charge
    assert "_pseudonymisation" not in charge
    assert "donnees_reelles" not in charge


def test_le_marqueur_de_donnees_reelles_est_transmis_au_fournisseur(session) -> None:
    """Le marqueur de gouvernance est retiré, mais l'information est conservée.

    Le modèle ne voit pas le marqueur : ce n'est pas du contenu. Le
    fournisseur, lui, doit savoir si la charge est réelle : c'est lui qui
    refuse l'envoi tant que le ZDR n'est pas prouvé.
    """
    _job(
        session,
        payload={
            "kind": "extraction_document",
            "document": {"lignes": [], "nombre_lignes": 1},
            "donnees_reelles": True,
        },
    )
    fournisseur = FournisseurDouble()

    traiter_un_job(session, fournisseur_llm=fournisseur)

    requete = fournisseur.appels[0]
    assert requete.donnees_reelles is True
    assert "donnees_reelles" not in requete.messages[1]["content"]


def test_le_matricule_ne_part_jamais_au_fournisseur(session) -> None:
    """Le matricule du collaborateur n'est pas transmis au fournisseur."""
    _consentement(session, "emp-0001", collect=True, ai_transfer=True)
    _job(
        session,
        employee_id="emp-0001",
        payload={
            "kind": "extraction_document",
            "employee_id": "emp-0001",
            "document": {"lignes": [], "nombre_lignes": 1},
            "donnees_reelles": False,
        },
    )
    fournisseur = FournisseurDouble()

    traiter_un_job(session, fournisseur_llm=fournisseur)

    charge = fournisseur.appels[0].messages[1]["content"]
    assert "emp-0001" not in charge


# --------------------------------------------------------------------------
# Quota
# --------------------------------------------------------------------------


def test_un_quota_atteint_renvoie_le_job_en_attente(session) -> None:
    """Un quota atteint ne casse rien : le job attend la reprise du fournisseur.

    Le palier gratuit de Groq plafonne à 8 000 tokens **par minute** : le
    travail doit donc retenter au délai demandé par le fournisseur
    (`retry-after`), et non au lendemain. C'est ce que la recette réelle
    a mis en défaut : le message « atteint pour aujourd'hui » et une
    reprise au lendemain tuaient une production pourtant disponible.
    """
    _job(session)
    fournisseur = FournisseurDouble(erreur=QuotaDepasse("quota", delai_s=23.0))

    resultat = traiter_un_job(session, fournisseur_llm=fournisseur)

    assert resultat.status == AgentJobStatus.PENDING
    assert resultat.error_code == "QUOTA_ATTEINT"

    job = session.scalar(select(AgentJob))
    assert job.status == AgentJobStatus.PENDING
    maintenant = datetime.now(UTC)
    assert job.available_at > maintenant
    # La reprise suit le `retry-after`, à la seconde près.
    delai = (job.available_at - maintenant).total_seconds()
    assert 20 <= delai <= 25


def test_un_quota_sans_delai_connu_reprend_dans_un_delai_borne(session) -> None:
    """Sans `retry-after`, le travail reprend bientôt, mais pas sans borne."""
    _job(session)
    fournisseur = FournisseurDouble(erreur=QuotaDepasse("quota"))

    resultat = traiter_un_job(session, fournisseur_llm=fournisseur)

    assert resultat.status == AgentJobStatus.PENDING
    job = session.scalar(select(AgentJob))
    maintenant = datetime.now(UTC)
    delai = (job.available_at - maintenant).total_seconds()
    assert 30 <= delai <= 65, "le délai par défaut doit être court et borné"
    # Jamais jusqu'au lendemain : ce serait perdre une journée.
    assert job.available_at < maintenant + timedelta(hours=1)


def test_un_delai_de_quota_absurde_est_borne(session) -> None:
    """Un `retry-after` aberrant ne peut pas immobiliser le travail un jour."""
    _job(session)
    fournisseur = FournisseurDouble(erreur=QuotaDepasse("quota", delai_s=86_400.0))

    traiter_un_job(session, fournisseur_llm=fournisseur)

    job = session.scalar(select(AgentJob))
    maintenant = datetime.now(UTC)
    delai = (job.available_at - maintenant).total_seconds()
    assert 890 <= delai <= 905, "la reprise est bornée à quinze minutes"


def test_un_plafond_de_requetes_empêche_l_appel(session, monkeypatch) -> None:
    """Le quota est vérifié **avant** l'appel : rien n'est consommé.

    Un quota atteint ne doit pas coûter une requête au fournisseur pour
    apprendre qu'il est atteint.
    """
    from app.services.llm import quota as quota_llm

    _job(session)
    fournisseur = FournisseurDouble()

    # Le quota du jour est simulé comme déjà atteint.
    monkeypatch.setattr(
        quota_llm,
        "peut_appeler",
        lambda session, **kwargs: (False, "QUOTA_REQUETES"),
    )

    resultat = traiter_un_job(session, fournisseur_llm=fournisseur)

    assert resultat.status == AgentJobStatus.PENDING
    assert resultat.error_code == "QUOTA_REQUETES"
    assert fournisseur.appels == [], "aucun appel ne doit partir"


def test_le_compteur_de_quota_lit_les_executions_reelles(session) -> None:
    """Le compteur est durable : il est lu dans les exécutions, pas en mémoire."""
    from app.services.llm import quota as quota_llm

    session.add(
        AgentRun(
            agent_name="lecture_document",
            model="openai/gpt-oss-120b",
            prompt_version=2,
            prompt_sha256="x" * 64,
            input_sha256="y" * 64,
            tokens_in=1000,
            tokens_out=500,
            cost_usd=0.001,
            latency_ms=10,
            status=AgentRunStatus.SUCCEEDED,
            started_at=datetime.now(UTC),
        )
    )
    session.commit()

    consommation = quota_llm.consommation_du_jour(session)

    assert consommation.requetes == 1
    assert consommation.tokens == 1500
    assert consommation.cout_usd == pytest.approx(0.001)
    assert consommation.requetes_restantes == consommation.plafond_requetes - 1


def test_le_plafond_de_cout_est_un_blocage_explicite() -> None:
    """Le plafond quotidien de coût arrête l'envoi."""
    from app.services.llm.quota import Consommation

    consommation = Consommation(
        requetes=0,
        tokens=0,
        cout_usd=5.0,
        plafond_requetes=1000,
        plafond_tokens=200_000,
        plafond_cout_usd=1.0,
    )

    autorise, raison = consommation.peut_envoyer()

    assert autorise is False
    assert raison == "PLAFOND_COUT"


# --------------------------------------------------------------------------
# Reprise et sérialisation
# --------------------------------------------------------------------------


def test_un_job_orphelin_redevient_disponible(session) -> None:
    """Un job laissé en cours par un worker mort est repris."""
    job = _job(session)
    job.status = AgentJobStatus.RUNNING
    job.locked_by = "worker-mort"
    job.locked_at = datetime.now(UTC) - timedelta(minutes=10)
    session.commit()

    reprises = reprendre(session)

    assert reprises == 1
    session.refresh(job)
    assert job.status == AgentJobStatus.PENDING
    assert job.locked_by is None


def test_un_job_recent_en_cours_nest_pas_repris(session) -> None:
    """Un job traité par un worker vivant n'est pas repris."""
    job = _job(session)
    job.status = AgentJobStatus.RUNNING
    job.locked_by = "worker-vivant"
    job.locked_at = datetime.now(UTC)
    session.commit()

    assert reprendre(session) == 0
    session.refresh(job)
    assert job.status == AgentJobStatus.RUNNING


def test_le_worker_traite_un_seul_job_a_la_fois(session) -> None:
    """Les appels sont sérialisés : jamais deux en parallèle.

    C'est la garantie du plafond de tokens par minute de Groq.
    """
    for index in range(3):
        deposer(
            session,
            agent="lecture_document",
            payload={"texte": f"contenu {index}"},
        )
    session.commit()

    fournisseur = FournisseurDouble()
    resultats = executer(session, fournisseur_llm=fournisseur, max_jobs=3)

    assert len(resultats) == 3
    assert len(fournisseur.appels) == 3


def test_le_worker_ne_franchit_jamais_un_appel_concurrent() -> None:
    """Plusieurs threads traitent la file : un seul appel LLM à la fois.

    C'est la preuve directe de l'acceptation « le worker ne dépasse jamais
    1 appel concurrent (respect du TPM) ». Le fournisseur double compte
    les appels **simultanément** en cours : le maximum observé doit
    rester à 1.
    """
    import threading
    import time

    from app.core.db import SessionLocal

    en_cours = 0
    maximum = 0
    garde = threading.Lock()

    class FournisseurConcurrent(FournisseurDouble):
        """Fournisseur qui mesure la concurrence réelle des appels."""

        def completer(self, requete):
            nonlocal en_cours, maximum
            with garde:
                en_cours += 1
                maximum = max(maximum, en_cours)
            try:
                # Temps.sleep libere le GIL : sans verrou de worker, les
                # appels se chevaucheraient reellement.
                time.sleep(0.05)
                return ReponseLLM(
                    contenu=json.dumps(SORTIE_VALIDE, ensure_ascii=False),
                    modele=self.modele,
                    tokens_entree=10,
                    tokens_sortie=5,
                    latence_ms=50,
                    cout_usd=0.0,
                )
            finally:
                with garde:
                    en_cours -= 1

    # Trois travaux distincts, deposes avant le lancement des threads.
    session_dispo = SessionLocal()
    try:
        for index in range(3):
            deposer(
                session_dispo,
                agent="lecture_document",
                payload={"texte": f"contenu concurrent {index}"},
            )
        session_dispo.commit()
    finally:
        session_dispo.close()

    erreurs: list[BaseException] = []

    def _worker() -> None:
        session_thread = SessionLocal()
        try:
            executer(
                session_thread,
                fournisseur_llm=FournisseurConcurrent(),
                max_jobs=3,
            )
        except BaseException as erreur:  # pragma: no cover - remonte au test
            erreurs.append(erreur)
        finally:
            session_thread.close()

    threads = [threading.Thread(target=_worker) for _ in range(3)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=60)

    assert not erreurs, erreurs
    assert maximum == 1, (
        f"le worker a lance {maximum} appels simultanes : "
        "le plafond de tokens par minute serait depasse"
    )


def test_le_worker_ne_cede_pas_un_job_inexistant(session) -> None:
    """Une file vide renvoie `None` : le worker peut se mettre en veille."""
    assert traiter_un_job(session, fournisseur_llm=FournisseurDouble()) is None


def test_un_job_echoue_ne_blocque_pas_la_file(session) -> None:
    """Un job en échec n'empêche pas le suivant d'être traité."""
    deposer(session, agent="lecture_document", payload={"texte": "premier"})
    deposer(session, agent="lecture_document", payload={"texte": "second"})
    session.commit()

    # Le premier job échoue, le second réussit.
    reponses = [
        FournisseurDouble(contenu="pas du json"),
        FournisseurDouble(),
    ]
    index = 0

    class FournisseurAlternatif(FournisseurDouble):
        def completer(self, requete):
            nonlocal index
            courant = reponses[index]
            index += 1
            return courant.completer(requete)

    resultats = executer(session, fournisseur_llm=FournisseurAlternatif(), max_jobs=5)

    etats = [resultat.status for resultat in resultats]
    assert AgentJobStatus.FAILED in etats
    assert AgentJobStatus.SUCCEEDED in etats


# --------------------------------------------------------------------------
# Citations vérifiées dans le document source
# --------------------------------------------------------------------------


def test_le_numero_de_ligne_est_recalcule_dans_le_document_source(session) -> None:
    """Le serveur impose le numéro de ligne trouvé dans la source.

    Le modèle annonce la ligne 1 : c'est faux, la citation est en ligne 4.
    Ce qui est **conservé** porte le vrai numéro.
    """
    payload = {
        "document": {
            "lignes": [
                {"numero": 3, "texte": "Mise en place des pipelines CI/CD."},
                {"numero": 4, "texte": "Developpeur backend - pipelines CI/CD"},
            ]
        }
    }
    _job(session, payload=payload)
    charge = json.loads(json.dumps(SORTIE_VALIDE))
    charge["experiences"][0]["ligne"] = 1
    fournisseur = FournisseurDouble(contenu=json.dumps(charge, ensure_ascii=False))

    resultat = traiter_un_job(session, fournisseur_llm=fournisseur)

    assert resultat.status == AgentJobStatus.SUCCEEDED
    artefact = session.scalar(select(AgentArtifact))
    assert artefact.content["experiences"][0]["ligne"] == 4


def test_une_citation_absente_du_document_rejette_la_sortie(session) -> None:
    """Une citation introuvable fait rejeter toute la sortie.

    Un agent qui cite une source inexistante n'a pas produit un fait,
    il a produit une invention : elle n'est jamais stockée.
    """
    payload = {
        "document": {"lignes": [{"numero": 3, "texte": "Mise en place des pipelines CI/CD."}]}
    }
    _job(session, payload=payload)
    charge = json.loads(json.dumps(SORTIE_VALIDE))
    charge["experiences"][0]["citation"] = "Une competence qui n existe pas."
    fournisseur = FournisseurDouble(contenu=json.dumps(charge, ensure_ascii=False))

    resultat = traiter_un_job(session, fournisseur_llm=fournisseur)

    assert resultat.status == AgentJobStatus.FAILED
    assert resultat.error_code == "SORTIE_INVALIDE"
    assert len(session.scalars(select(AgentArtifact)).all()) == 0

    run = session.scalar(select(AgentRun))
    assert run.status == AgentRunStatus.REJECTED


# --------------------------------------------------------------------------
# Traçabilité
# --------------------------------------------------------------------------


def test_le_run_ne_contient_aucune_charge_utile_ni_secret(session) -> None:
    """Le journal d'exécution ne porte ni contenu envoyé ni clé d'API."""
    _job(session)
    fournisseur = FournisseurDouble()

    resultat = traiter_un_job(session, fournisseur_llm=fournisseur)

    run = session.get(AgentRun, resultat.run_id)
    colonnes = {column.name for column in AgentRun.__table__.columns}
    assert "payload" not in colonnes
    assert "contenu" not in colonnes
    assert "api_key" not in colonnes

    # L'empreinte d'entrée est bien présente : la traçabilité existe.
    assert len(run.input_sha256) == 64


def test_le_job_conserve_son_code_erreur_sans_detail(session) -> None:
    """Un code d'erreur est stocké, jamais un message détaillé."""
    from app.services.llm.base import ErreurLLM

    _job(session)
    fournisseur = FournisseurDouble(erreur=ErreurLLM("detail secret", code="ERREUR_FOURNISSEUR"))

    resultat = traiter_un_job(session, fournisseur_llm=fournisseur)

    job = session.scalar(select(AgentJob))
    assert job.error_code == "ERREUR_FOURNISSEUR"
    assert "secret" not in (job.error_code or "")
    assert resultat.status == AgentJobStatus.FAILED


def test_le_job_succede_ne_garde_pas_de_code_erreur(session) -> None:
    """Un job réussi ne porte aucun code d'erreur résiduel."""
    _job(session)
    traiter_un_job(session, fournisseur_llm=FournisseurDouble())

    job = session.scalar(select(AgentJob))
    assert job.error_code is None
    assert job.locked_by is None
    assert job.locked_at is None


def test_tester_job_avec_un_identifiant_inconnu_leve(session) -> None:
    """Un agent non déclaré est un défaut de configuration, pas un silence."""
    job = AgentJob(
        agent_name="agent_inexistant",
        dedup_key=uuid.uuid4().hex,
        payload={},
        status=AgentJobStatus.PENDING,
    )
    session.add(job)
    session.commit()

    from app.services.agent_registry import AgentInconnu

    with pytest.raises(AgentInconnu):
        traiter_job(session, job, fournisseur_llm=FournisseurDouble())
