"""Recette finale T10 : les preuves obligatoires, sans réseau.

Le plan Phase 3 rend cinq preuves obligatoires. Quatre d'entre elles ne
demandent **aucun** appel réseau : elles se prouvent avec un fournisseur
double, ou en l'absence même de fournisseur. C'est ce que vérifie ce
fichier ; la preuve avec le **vrai** Groq, elle, est produite par
`tools/recette_reelle_t10.py`, qui rejoue les preuves des lots T4 à T8 et
relève les mesures.

Ces tests sont le contrôle automatisé exigé par le plan : ils relisent le
journal du service et grepent les identifiants de la recette.
"""

from __future__ import annotations

import json
import logging
from typing import Any

import httpx
import pytest

from app.models import AgentRun
from app.models.enums import AgentRunStatus, Role, RoleSource
from tools.recette_reelle_t10 import (
    IDENTIFIANTS_NOMINATIFS,
    PLAFOND_FREE_TIER,
    SIGNATURE_DOUBLE,
    Referentiel,
    _entier_apres,
    _est_double,
    _percentile,
    mesurer_jour,
    verifier_contenu_non_relu,
    verifier_hygiene_journaux,
)

#: Collaborateur synthétique de la recette. Son identifiant, son adresse
#: et son nom ne doivent apparaître dans **aucun** journal.
EMPLOYEE = "emp-t10-journal"
EMAIL = "recette.t10-journal@exemple.invalid"
NOM = "ALPHA BETA"

#: Réponse d'un agent « entretien », conforme au schéma strict.
CONTENU_RELANCE = {
    "question": (
        "Vous mentionnez le redémarrage du conteneur : qu'est-ce qui a "
        "été mesuré, et sur quel hôte ?"
    ),
    "theme": "Docker",
    "elements_attendus": ["commande executee", "resultat observe"],
}


class FournisseurDouble:
    """Fournisseur local : il ne touche jamais le réseau."""

    def __init__(self, contenu: dict[str, Any] | None = None) -> None:
        self.contenu = contenu or CONTENU_RELANCE
        self.appels: list[Any] = []
        self.modele = "openai/gpt-oss-20b"

    def completer(self, requete: Any) -> Any:
        from app.services.llm.base import ReponseLLM

        self.appels.append(requete)
        return ReponseLLM(
            contenu=json.dumps(self.contenu, ensure_ascii=False),
            modele=self.modele,
            tokens_entree=120,
            tokens_sortie=45,
            latence_ms=250,
            cout_usd=0.00004,
        )


class TransportInterdit(httpx.HTTPTransport):
    """Transport qui compte les requêtes et répond en erreur.

    Il sert à prouver qu'un refus a eu lieu **avant** le réseau : si une
    requête part, le compteur change, et le test échoue.
    """

    def __init__(self) -> None:
        super().__init__()
        self.requetes = 0

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        self.requetes += 1
        return httpx.Response(500, json={"error": {"message": "appel interdit"}})


@pytest.fixture
def collaborateur(session):
    """Collaborateur synthétique, consentements accordés."""
    from app.models import Consent, EmployeeProfile, User

    compte = User(
        email=EMAIL,
        password_hash="recette-synthetique",
        role=Role.EMPLOYEE,
        role_source=RoleSource.ADMIN,
        employee_id=EMPLOYEE,
        full_name=NOM,
        department="GAMMA",
    )
    session.add(compte)
    session.flush()
    session.add(
        EmployeeProfile(
            user_id=compte.id,
            employee_id=EMPLOYEE,
            first_name="ALPHA",
            last_name="BETA",
            email=EMAIL,
            department="GAMMA",
            job_title="Developpeur",
            tools=[],
            past_trainings=[],
            preferences={},
        )
    )
    session.add(
        Consent(
            employee_id=EMPLOYEE,
            collect=True,
            share_with_supervisor=False,
            ai_transfer=True,
        )
    )
    session.commit()
    return compte


# ---------------------------------------------------------------------------
# Preuve 4 — réversibilité
# ---------------------------------------------------------------------------


def test_le_retrait_du_consentement_ia_annule_le_travail_avant_tout_appel_reseau(
    session, collaborateur
) -> None:
    """Le retrait du transfert IA annule le travail, sans appel réseau."""
    from app.agents import interviewer
    from app.models.enums import AgentJobStatus
    from app.services import profile
    from app.worker import traiter_job

    transport = TransportInterdit()
    client = httpx.Client(transport=transport, timeout=5.0)
    fournisseur = FournisseurDouble()

    travail = interviewer.deposer_relance(
        session,
        EMPLOYEE,
        "Docker",
        "Je l'utilise au quotidien pour builder mes images.",
        donnees_reelles=False,
    )
    session.commit()
    assert travail.status == AgentJobStatus.PENDING

    profile.modifier_consentement(
        session,
        EMPLOYEE,
        collect=None,
        share_with_supervisor=None,
        raison="Retrait du transfert IA — test de réversibilité.",
        ai_transfer=False,
    )

    # Le travail est annulé **au moment du retrait**, pas au moment du
    # traitement : c'est ce qui garantit qu'aucun appel ne partira.
    assert travail.status == AgentJobStatus.CANCELLED
    assert travail.error_code == "CONSENTEMENT_IA_RETIRE"

    resultat = traiter_job(session, travail, fournisseur_llm=fournisseur)
    session.commit()

    assert resultat.status == AgentJobStatus.CANCELLED
    assert resultat.error_code == "CONSENTEMENT_IA_RETIRE"
    assert transport.requetes == 0
    assert fournisseur.appels == []
    client.close()


# ---------------------------------------------------------------------------
# Preuve 2 — hygiène des journaux
# ---------------------------------------------------------------------------


def test_le_journal_ne_nomme_aucun_collaborateur(session, collaborateur, caplog) -> None:
    """Le journal du service ne contient aucun identifiant de collaborateur."""
    from app.agents import interviewer
    from app.worker import traiter_job

    caplog.set_level(logging.DEBUG, logger="workadapt.worker")
    caplog.set_level(logging.DEBUG, logger="workadapt.llm")

    fournisseur = FournisseurDouble()
    travail = interviewer.deposer_relance(
        session,
        EMPLOYEE,
        "Docker",
        "Je l'utilise au quotidien pour builder mes images.",
        donnees_reelles=False,
    )
    session.commit()

    resultat = traiter_job(session, travail, fournisseur_llm=fournisseur)
    session.commit()

    assert resultat.status.value == "SUCCEEDED"
    assert caplog.text, "le journal du worker est vide : le contrôle ne prouve rien"

    for interdit in (EMPLOYEE, EMAIL, NOM, "GAMMA"):
        assert interdit not in caplog.text, (
            f"le journal contient l'identifiant {interdit!r} : "
            "le service journalise une donnée nominative"
        )

    # Le contrôle du dépôt applique la même règle à tous les identifiants
    # de la recette, pas seulement à celui de ce test.
    assert EMPLOYEE not in IDENTIFIANTS_NOMINATIFS
    assert verifier_hygiene_journaux(caplog.text, (EMPLOYEE,)) == []


def test_le_controle_du_journal_signale_une_fuite() -> None:
    """Le contrôle des journaux détecte une fuite : il ne doit pas crier au loup."""
    journal = "job 1234 termine : modele=openai/gpt-oss-20b tokens=165 latence=250ms"
    assert verifier_hygiene_journaux(journal, IDENTIFIANTS_NOMINATIFS) == []

    fuite = "job 1234 annule pour emp-t10-recette (recette.t10@exemple.invalid)"
    trouvees = verifier_hygiene_journaux(fuite, IDENTIFIANTS_NOMINATIFS)
    assert trouvees
    assert trouvees[0]["identifiant"] == "emp-t10-recette"


# ---------------------------------------------------------------------------
# Preuve 5 — mode dégradé
# ---------------------------------------------------------------------------


def test_sans_cle_l_appel_echoue_proprement_et_le_repli_deterministe_tient(
    session, collaborateur
) -> None:
    """Sans clé, l'appel échoue proprement et le repli du serveur reste servi."""
    from app.agents import interviewer
    from app.core.config import settings
    from app.models.enums import AgentJobStatus
    from app.services.llm.groq import GroqFournisseur
    from app.worker import traiter_job

    transport = TransportInterdit()
    client = httpx.Client(transport=transport, timeout=5.0)
    fournisseur = GroqFournisseur(
        client=client,
        cle_api="",
        base_url=settings.llm_base_url.rstrip("/"),
        timeout_s=5.0,
        max_retries=0,
    )

    theme = "Kubernetes"
    reponse = "Je deploie des pods sur un cluster de recette."
    travail = interviewer.deposer_relance(session, EMPLOYEE, theme, reponse, donnees_reelles=False)
    session.commit()

    resultat = traiter_job(session, travail, fournisseur_llm=fournisseur)
    session.commit()

    assert resultat.status == AgentJobStatus.FAILED
    assert resultat.error_code == "FOURNISSEUR_NON_CONFIGURE"
    assert transport.requetes == 0, "l'appel a eu lieu malgré l'absence de clé"

    # Le filet de sécurité du serveur reste tendu : une question
    # déterministe est proposée, et elle est **étiquetée** comme telle.
    etat = interviewer.etat_relance(session, EMPLOYEE, theme, reponse)
    assert etat["source"] == "deterministe"
    assert etat["question"]
    assert "Relance indisponible" in (etat["message"] or "")
    assert "déterministes" in (etat["libelle"] or "")
    client.close()


# ---------------------------------------------------------------------------
# Preuve 1 — le contenu produit n'est pas une relecture
# ---------------------------------------------------------------------------


def test_un_contenu_produit_par_agent_n_est_pas_une_relecture_du_referentiel() -> None:
    """Un contenu genuinely produit n'est pas une relecture du référentiel."""
    referentiel = Referentiel.charger()

    production = {
        "titre": "Parcours Docker pour un profil qui Ships en production",
        "resume": (
            "Ce parcours part de l'incident de redémarrage observé sur le "
            "poste et cible la maîtrise des images multi-étages."
        ),
        "objectifs": ["Sécuriser la chaîne de construction", "Mesurer un déploiement"],
    }

    verdict = verifier_contenu_non_relu(production, referentiel)

    assert verdict["est_relecture"] is False
    assert verdict["empreinte_dans_referentiel"] is False
    assert verdict["taux_reprise"] < 0.5
    assert verdict["chaines_reprises"] == 0


def test_le_referentiel_lui_meme_est_detecte_comme_une_relecture() -> None:
    """Contrôle négatif : le référentiel doit être détecté comme relu.

    Un contrôle qui ne détecte rien ne prouve rien : il faut donc vérifier
    qu'il sait détecter une relecture.
    """
    referentiel = Referentiel.charger()

    verdict = verifier_contenu_non_relu(referentiel.knowledge[0], referentiel)

    assert verdict["est_relecture"] is True
    assert verdict["empreinte_dans_referentiel"] is True
    assert verdict["taux_reprise"] == pytest.approx(1.0)


# ---------------------------------------------------------------------------
# Mesures
# ---------------------------------------------------------------------------


def test_les_mesures_relevent_les_executions_reelles(session) -> None:
    """Les mesures sont lues dans les exécutions, pas estimées."""
    from datetime import UTC, datetime

    for index, (statut, latence, tokens) in enumerate(
        [
            (AgentRunStatus.SUCCEEDED, 100, 1000),
            (AgentRunStatus.SUCCEEDED, 200, 2000),
            (AgentRunStatus.REJECTED, 300, 3000),
            (AgentRunStatus.FAILED, 400, 4000),
        ]
    ):
        session.add(
            AgentRun(
                agent_name="trainer" if index % 2 == 0 else "analyst",
                model="openai/gpt-oss-20b",
                prompt_version=1,
                prompt_sha256="a" * 64,
                input_sha256="b" * 64,
                tokens_in=tokens,
                tokens_out=tokens // 2,
                cost_usd=0.001,
                latency_ms=latence,
                status=statut,
                started_at=datetime.now(UTC),
            )
        )
    session.commit()

    mesures = mesurer_jour(session)

    assert mesures["totaux"]["requetes"] == 4
    assert mesures["totaux"]["tokens"] == 15000
    assert mesures["totaux"]["rejets"] == 1
    assert mesures["totaux"]["echecs"] == 1
    assert mesures["taux_rejet_sortie"] == pytest.approx(0.25)
    assert mesures["latence_p50_ms"] == 200
    assert mesures["latence_p95_ms"] == 400
    assert "par_agent" in mesures
    assert set(mesures["par_agent"]) == {"trainer", "analyst"}


def test_le_percentile_est_calculé_par_rang() -> None:
    """Le percentile ne dépend pas d'une interpolation qui déformerait la lecture."""
    assert _percentile([], 50) == 0
    assert _percentile([10], 95) == 10
    assert _percentile([10, 20, 30, 40], 50) == 20
    assert _percentile([10, 20, 30, 40], 95) == 40


# ---------------------------------------------------------------------------
# Séparation des appels réels et des mesures simulées
# ---------------------------------------------------------------------------


def test_les_mesures_a_fournisseur_double_sont_separees_des_appels_reels(session) -> None:
    """Les doublons de mesure ne doivent pas gonfler la consommation de Groq.

    Les preuves T7 et T8 mesurent le nombre d'appels d'un lot avec un
    fournisseur double : ces appels ne touchent pas le réseau et leurs
    compteurs de tokens sont factices. Les compter comme une
    consommation réelle rendrait le rapport faux.
    """
    from datetime import UTC, datetime

    instant = datetime.now(UTC)
    session.add(
        AgentRun(
            agent_name="trainer",
            model="openai/gpt-oss-120b",
            prompt_version=1,
            prompt_sha256="a" * 64,
            input_sha256="b" * 64,
            tokens_in=4000,
            tokens_out=1200,
            cost_usd=0.002,
            latency_ms=2500,
            status=AgentRunStatus.SUCCEEDED,
            started_at=instant,
        )
    )
    for _index in range(2):
        session.add(
            AgentRun(
                agent_name="analyst",
                model="openai/gpt-oss-20b",
                prompt_version=1,
                prompt_sha256="a" * 64,
                input_sha256="b" * 64,
                tokens_in=SIGNATURE_DOUBLE["tokens_in"],
                tokens_out=SIGNATURE_DOUBLE["tokens_out"],
                cost_usd=0.0002,
                latency_ms=SIGNATURE_DOUBLE["latency_ms"],
                status=AgentRunStatus.SUCCEEDED,
                started_at=instant,
            )
        )
    session.commit()

    mesures = mesurer_jour(session)

    reels = mesures["executions_reelles"]
    simules = mesures["executions_simulees"]
    assert reels["requetes"] == 1
    assert reels["tokens"] == 5200
    assert simules["requetes"] == 2
    assert simules["tokens"] == 1600
    # Les quotes du palier gratuit sont calculées sur le **réel**.
    assert mesures["consommation_tokens_pourcent_du_plafond"] == pytest.approx(
        round(5200 / PLAFOND_FREE_TIER["tokens_jour"], 6)
    )
    # Et le détail par agent ne montre que les appels réels.
    assert set(mesures["par_agent"]) == {"trainer"}


def test_une_execution_reelle_n_est_pas_pris_pour_un_double() -> None:
    """Un compteur proche, mais différent, reste un appel réel."""
    assert _est_double(("analyst", AgentRunStatus.SUCCEEDED, 500, 300, 0.0, 300)) is True
    assert _est_double(("analyst", AgentRunStatus.SUCCEEDED, 500, 300, 0.0, 301)) is False
    assert _est_double(("trainer", AgentRunStatus.SUCCEEDED, 5200, 1200, 0.0, 2500)) is False


def test_les_compteurs_annonces_par_les_preuves_sont_lus() -> None:
    """Les compteurs affichés par les preuves sont relus, pas devinés."""
    sortie = (
        "  requetes totales parties           : 2\n"
        "  appels du fournisseur double       : 2\n"
        "  duree de la preuve                 : 6.19 s\n"
    )
    assert _entier_apres(sortie, "requetes totales parties") == 2
    assert _entier_apres(sortie, "appels du fournisseur double") == 2
    # Un libellé absent ne donne pas de chiffre inventé.
    assert _entier_apres(sortie, "libelle absent") is None
