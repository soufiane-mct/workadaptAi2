"""Entretien de diagnostic : le questionnaire suit le **métier** du collaborateur.

Un collaborateur de gestion administrative ne reçoit pas les questions du
questionnaire de développement. Ces tests prouvent que :

1. les **identifiants** des thèmes ne changent jamais — une réponse déjà
   conservée reste rattachée à son thème ;
2. les **questions** et les **mots-clés** viennent du métier ;
3. le **diagnostic** est recalculé sur le questionnaire du métier ;
4. la **relance déterministe** reprend le vocabulaire du métier ;
5. l'**API** sert le questionnaire du métier du collaborateur.

Aucun appel réseau : ces tests sont **déterministes**.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db.seed import EMPLOYEE_ID, seed
from app.main import app
from app.models import EmployeeProfile
from app.models.enums import Domain
from app.services import interview

client = TestClient(app)

MOT_DE_PASSE = "Demo2026!"


@pytest.fixture
def collaborateur_rh(session):
    """Collaborateur de ressources humaines, dont le métier est enregistré."""
    seed(session, MOT_DE_PASSE)
    profil = session.scalar(
        select(EmployeeProfile).where(EmployeeProfile.employee_id == EMPLOYEE_ID)
    )
    assert profil is not None
    profil.domain = Domain.RH
    session.commit()
    return profil


def _connexion() -> dict[str, str]:
    reponse = client.post(
        "/api/v1/auth/login",
        json={"email": "soufiane.mechta@workadapt.demo", "password": MOT_DE_PASSE},
    )
    assert reponse.status_code == 200, reponse.text
    return {"Authorization": f"Bearer {reponse.json()['access_token']}"}


# --------------------------------------------------------------------------
# Le questionnaire : mêmes thèmes, questions du métier
# --------------------------------------------------------------------------


def test_les_identifiants_des_themes_ne_changent_jamais() -> None:
    """Un thème est un thème, quel que soit le métier.

    Les identifiants ne changent pas : une réponse déjà conservée reste
    rattachée à son thème, même si le collaborateur change de métier.
    """
    identifiants = {
        domaine: [etape["id"] for etape in interview.script_pour(domaine)]
        for domaine in (
            Domain.DEV,
            Domain.RH,
            Domain.FINANCE,
            Domain.CUSTOMER_SERVICE,
            Domain.ADMINISTRATION,
            Domain.DESIGN,
            Domain.MARKETING,
            Domain.DATA_AI,
            Domain.ECOMMERCE,
            Domain.AUDIT_QUALITY,
        )
    }
    reference = identifiants[Domain.DEV]
    for domaine, themes in identifiants.items():
        assert themes == reference, f"« {domaine.value} » a d'autres thèmes"


def test_les_questions_suivent_le_metier() -> None:
    """Un comptable et un développeur ne se posent pas les mêmes questions."""
    dev = interview.script_pour(Domain.DEV)[0]
    finance = interview.script_pour(Domain.FINANCE)[0]
    rh = interview.script_pour(Domain.RH)[0]

    assert dev["prompt"] != finance["prompt"]
    assert dev["prompt"] != rh["prompt"]
    # La question du finance parle de son unité de travail.
    assert "comptable" in finance["prompt"].lower()
    assert "responsable rh" in rh["prompt"].lower()


def test_les_mots_cles_sont_ceux_du_metier() -> None:
    """Les mots-clés viennent du référentiel du métier.

    Le vocabulaire **spécifique** passe d'abord : relancer sur « Sage,
    rapprochement bancaire » est utile à un comptable, relancer sur
    « tableur, rédaction » ne l'est pas.
    """
    finance = interview.etape_par_id("daily", Domain.FINANCE)
    assert finance is not None
    mots = " ".join(finance["keywords"]).lower()
    assert "sage" in mots
    assert "excel" in mots  # le socle transversal reste disponible


def test_chaque_metier_du_referentiel_a_un_questionnaire() -> None:
    """Tous les métiers du produit ont un questionnaire propre.

    Un métier sans questionnaire retomberait sur celui du développement :
    ce serait poser des questions hors sujet.
    """
    for domaine in Domain:
        if domaine == Domain.OTHER:
            continue
        script = interview.script_pour(domaine)
        assert len(script) == 5, f"« {domaine.value} » n'a pas de questionnaire"
        assert all(etape["prompt"] for etape in script)
        assert all(etape["keywords"] for etape in script)


def test_un_profil_sans_metier_recoit_le_questionnaire_par_defaut() -> None:
    """Aucun métier n'est inventé : sans métier, c'est le questionnaire par défaut."""
    script = interview.script_pour(None)
    assert script == interview.script_pour(Domain.DEV)


# --------------------------------------------------------------------------
# La relance : le vocabulaire du métier
# --------------------------------------------------------------------------


def test_la_relance_deterministe_emploie_le_vocabulaire_du_metier() -> None:
    """La relance propose les mots-clés du métier, pas ceux d'un autre métier."""
    relance_finance = interview.relance_deterministe(
        "daily", "Je fais des tableaux.", Domain.FINANCE
    )
    relance_dev = interview.relance_deterministe(
        "daily", "Je fais des tableaux.", Domain.DEV
    )

    assert relance_finance != relance_dev
    finance = interview.etape_par_id("daily", Domain.FINANCE)
    assert finance is not None
    assert any(mot in relance_finance.lower() for mot in finance["keywords"][:3])


def test_la_relance_deterministe_ne_dit_pas_ce_qui_est_connu() -> None:
    """Une réponse qui cite déjà le vocabulaire n'est pas relancée dessus."""
    finance = interview.etape_par_id("daily", Domain.FINANCE)
    assert finance is not None
    reponse = " ".join(finance["keywords"][:3])
    relance = interview.relance_deterministe("daily", reponse, Domain.FINANCE)
    for mot in finance["keywords"][:3]:
        assert mot.lower() not in relance.lower()


def test_une_relance_sur_un_theme_inconnu_reste_generique() -> None:
    """Hors questionnaire, la relance est générique — et elle le dit."""
    relance = interview.relance_deterministe("theme_inconnu", "Une réponse.")
    assert relance == interview.RELANCE_GENERIQUE


# --------------------------------------------------------------------------
# Le diagnostic : recalculé sur le questionnaire du métier
# --------------------------------------------------------------------------


def test_le_diagnostic_depend_du_questionnaire_du_metier() -> None:
    """La même réponse n'est pas lue de la même façon selon le métier.

    Les mots-clés du développement (conteneur, pipeline, déploiement) ne
    comptent pas pour un comptable : sa réponse reste déclarative, et le
    diagnostic le dit.
    """
    reponses = {
        "daily": "Je construis des conteneurs et je pousse en pipeline, "
        "avec des deploiements testes chaque jour.",
    }
    statuts = {"daily": "VALIDE"}

    dev = interview.diagnostic(reponses, statuts, Domain.DEV)
    finance = interview.diagnostic(reponses, statuts, Domain.FINANCE)

    assert dev["globalScore"] > finance["globalScore"]
    # Pour un developpeur, la reponse decrit une pratique verifiable : elle
    # devient un point d'appui. Pour un comptable, elle reste declarative.
    assert any("pratique décrite" in texte for texte in dev["strengths"])
    assert not any("pratique décrite" in texte for texte in finance["strengths"])
    assert any("déclarative" in texte for texte in finance["watchpoints"])


def test_les_reponses_hors_questionnaire_du_metier_sont_ignorees() -> None:
    """Le navigateur ne peut pas ajouter un thème."""
    reponses = interview.reponses_valides(
        {"daily": "Une réponse.", "theme_inconnu": "Une autre réponse."},
        Domain.FINANCE,
    )
    assert reponses == {"daily": "Une réponse."}

    statuts = interview.statuts_valides(
        {"daily": "VALIDE", "theme_inconnu": "VALIDE"}, Domain.FINANCE
    )
    assert statuts == {"daily": "VALIDE"}


# --------------------------------------------------------------------------
# L'API : le questionnaire du métier du collaborateur
# --------------------------------------------------------------------------


def test_l_api_sert_le_questionnaire_du_metier(session, collaborateur_rh) -> None:
    """C'est le serveur qui décide du questionnaire : le métier enregistré."""
    reponse = client.get("/api/v1/profil/entretien", headers=_connexion())

    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    premier = corps["script"][0]
    assert "responsable rh" in premier["prompt"].lower()
    assert premier["keywords"]


def test_l_api_ignore_un_theme_hors_questionnaire_du_metier(
    session, collaborateur_rh
) -> None:
    """Une réponse sur un thème inconnu n'est jamais conservée."""
    reponse = client.post(
        "/api/v1/profil/entretien",
        json={
            "answers": {"theme_inconnu": "Une réponse qui n'existe pas."},
            "statuses": {"theme_inconnu": "VALIDE"},
        },
        headers=_connexion(),
    )

    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert corps["session"]["answers"] == {}
    assert corps["declared_skills"] == []


def test_une_relance_sur_un_theme_inconnu_est_refusee(session, collaborateur_rh) -> None:
    """La garde du serveur s'applique aussi aux relances."""
    reponse = client.post(
        "/api/v1/profil/entretien/relance",
        json={"theme": "theme_inconnu", "reponse": "Une réponse."},
        headers=_connexion(),
    )

    assert reponse.status_code == 422, reponse.text
