"""Contrat HTTP de la veille technologique.

La veille est un espace d'**administration** : l'agent produit des
propositions, un humain décide, et le serveur publie. Ces tests vérifient
le contrat exposed par l'API :

1. **les routes sont réservées à l'administrateur** — un collaborateur
   n'y accède pas ;
2. **l'état est lisible** — catalogue, propositions et budget de recherche
   sont exposés ;
3. **la décision est possible** — approuver, refuser, demander une
   modification, et chaque décision change l'état ;
4. **la veille est bloquée sans rétention zéro** — le service HTTP ne
   dépose aucun travail sur des données réelles tant que la ZDR n'est pas
   prouvée, et il le dit ;
5. **la recherche web sans clé n'est pas simulée** — l'état indique que
   le fournisseur est indisponible.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.db.seed import seed
from app.main import app
from app.models import CatalogueProposal, Skill
from app.models.enums import ProposalOrigin

client = TestClient(app)

MOT_DE_PASSE = "Demo2026!"
EMAIL_ADMIN = "yassine.berrada@workadapt.demo"
EMAIL_EMPLOYE = "soufiane.mechta@workadapt.demo"


def connexion(email: str, mot_de_passe: str = MOT_DE_PASSE) -> dict[str, str]:
    """Jeton d'accès d'un compte de démonstration."""
    reponse = client.post("/api/v1/auth/login", json={"email": email, "password": mot_de_passe})
    assert reponse.status_code == 200, reponse.text
    return {"Authorization": f"Bearer {reponse.json()['access_token']}"}


@pytest.fixture
def proposition(session) -> CatalogueProposal:
    """Proposition en attente, déposée par la veille."""
    from app.services import catalogue_proposals

    seed(session, MOT_DE_PASSE)
    creee = catalogue_proposals.deposer(
        session,
        outil="terraform",
        libelle="Terraform",
        famille="Infrastructure",
        justification=(
            "Douze observations de cet outil ont été relevées sur les postes, "
            "et il ne figure pas encore au catalogue."
        ),
        sources=[
            {
                "url": "observation:9f2c1a4b7d0e5c38",
                "date": "2026-12-08",
                "titre": "Usage observé de terraform",
                "type": "OBSERVATION",
            }
        ],
        origine=ProposalOrigin.SIGNAL_LOCAL,
    )
    assert creee is not None
    session.commit()
    session.refresh(creee)
    return creee


def test_l_administrateur_lit_l_etat_de_la_veille(session) -> None:
    """L'état expose le catalogue, les propositions et le budget de recherche."""
    seed(session, MOT_DE_PASSE)

    reponse = client.get("/api/v1/admin/veille", headers=connexion(EMAIL_ADMIN))

    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert corps["catalogue"]["version"]
    assert corps["catalogue"]["empreinte"]
    assert corps["recherche_web"]["plafond_jour"] > 0
    assert "PENDING" in corps["propositions"]


def test_un_collaborateur_n_accede_pas_a_la_veille(session) -> None:
    """La veille est un espace d'administration."""
    seed(session, MOT_DE_PASSE)

    reponse = client.get("/api/v1/admin/veille", headers=connexion(EMAIL_EMPLOYE))

    assert reponse.status_code == 403


def test_les_propositions_sont_listees_avec_leurs_sources(session, proposition) -> None:
    """Chaque proposition porte ses sources datées."""
    reponse = client.get("/api/v1/admin/veille/propositions", headers=connexion(EMAIL_ADMIN))

    assert reponse.status_code == 200, reponse.text
    elements = reponse.json()
    assert len(elements) == 1
    element = elements[0]
    assert element["outil"] == "terraform"
    assert element["statut"] == "PENDING"
    assert element["origine"] == "SIGNAL_LOCAL"
    assert element["sources"][0]["date"] == "2026-12-08"
    assert element["sources"][0]["reference"].startswith("observation:")


def test_une_proposition_peut_etre_refusee(session, proposition) -> None:
    """Le refus conserve son motif et change l'état."""
    reponse = client.post(
        f"/api/v1/admin/veille/propositions/{proposition.id}/refuser",
        headers=connexion(EMAIL_ADMIN),
        json={"motif": "Usage trop ponctuel pour justifier une entrée au catalogue."},
    )

    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert corps["statut"] == "REJECTED"
    assert "ponctuel" in corps["motif"]


def test_une_proposition_peut_etre_renvoyee(session, proposition) -> None:
    """La demande de modification ramène la proposition au producteur."""
    reponse = client.post(
        f"/api/v1/admin/veille/propositions/{proposition.id}/demander-modification",
        headers=connexion(EMAIL_ADMIN),
        json={"motif": "Préciser la famille de l'outil."},
    )

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["statut"] == "CHANGES_REQUESTED"


def test_une_approbation_publie_une_version(session, proposition) -> None:
    """L'approbation est le seul chemin de publication."""
    session.add(Skill(code="devops", label="DevOps", category="Technique"))
    session.commit()

    reponse = client.post(
        f"/api/v1/admin/veille/propositions/{proposition.id}/approuver",
        headers=connexion(EMAIL_ADMIN),
        json={
            "motif": "Usage régulier sur les postes, à suivre.",
            "competence_code": "devops",
        },
    )

    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert corps["statut"] == "APPROVED"
    assert corps["competence_code"] == "devops"
    assert corps["version_appliquee"]


def test_une_competence_inexistante_est_refusee(session, proposition) -> None:
    """Le serveur refuse une compétence inventée."""
    reponse = client.post(
        f"/api/v1/admin/veille/propositions/{proposition.id}/approuver",
        headers=connexion(EMAIL_ADMIN),
        json={
            "motif": "Usage régulier sur les postes, à suivre.",
            "competence_code": "competence-inventee",
        },
    )

    assert reponse.status_code == 409
    assert "n'existe pas" in reponse.json()["detail"]


def test_une_veille_reelle_est_bloquee_sans_zdr(session, monkeypatch) -> None:
    """Sans rétention zéro prouvée, la veille ne dépose aucun travail."""
    from app.core.config import settings

    monkeypatch.setattr(settings, "llm_allow_real_data", False)
    # Organisation réelle : le chemin synthétique n'est pas ouvert.
    monkeypatch.setattr(settings, "llm_synthetic_organization_slugs", "")
    seed(session, MOT_DE_PASSE)

    reponse = client.post(
        "/api/v1/admin/veille/lancer",
        headers=connexion(EMAIL_ADMIN),
        json={"requetes_web": []},
    )

    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert corps["bloque"] == "DONNEES_REELLES_BLOQUEES"
    assert corps["lots"] == 0
    assert corps["jobs"] == []


def _observation(session, outil: str = "terraform") -> None:
    """Observation réelle du collecteur : un outil hors catalogue candidat."""
    from datetime import UTC, datetime

    from app.models import CollectionEvent
    from app.models.enums import CollectionEventType, CollectionSource

    session.add(
        CollectionEvent(
            employee_id="emp-t8-001",
            event_id=f"evt-veille-{outil}",
            source=CollectionSource.COLLECTOR,
            event_type=CollectionEventType.APP_USAGE,
            occurred_at=datetime.now(UTC),
            label=f"{outil} — 1 h 00 d'activité",
            detail="Activité de bureau relevée par le collecteur local.",
            skill_codes=[],
            observed=True,
            confidence=0.6,
            proof="Collecteur local",
            payload={"app": {"tool": outil, "name": outil}},
        )
    )
    session.flush()


def test_la_veille_en_organisation_synthetique_depose_une_charge_synthetique(
    session,
) -> None:
    """Organisation déclarée synthétique : la veille part sans exiger la ZDR."""
    from sqlalchemy import select

    from app.core.config import settings
    from app.models import AgentJob

    assert settings.llm_allow_real_data is False
    seed(session, MOT_DE_PASSE)
    _observation(session)
    session.commit()

    reponse = client.post(
        "/api/v1/admin/veille/lancer",
        headers=connexion(EMAIL_ADMIN),
        json={"requetes_web": []},
    )

    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert corps["bloque"] is None
    assert corps["lots"] >= 1
    assert len(corps["jobs"]) == corps["lots"]
    session.expire_all()
    travaux = session.scalars(select(AgentJob).where(AgentJob.agent_name == "watch")).all()
    assert travaux
    assert all(travail.payload["donnees_reelles"] is False for travail in travaux)


def test_la_veille_en_organisation_reelle_avec_zdr_depose_une_charge_reelle(
    session, monkeypatch
) -> None:
    """Organisation réelle avec ZDR : la charge est marquée réelle."""
    from sqlalchemy import select

    from app.core.config import settings
    from app.models import AgentJob

    monkeypatch.setattr(settings, "llm_synthetic_organization_slugs", "")
    monkeypatch.setattr(settings, "llm_allow_real_data", True)
    seed(session, MOT_DE_PASSE)
    _observation(session)
    session.commit()

    reponse = client.post(
        "/api/v1/admin/veille/lancer",
        headers=connexion(EMAIL_ADMIN),
        json={"requetes_web": []},
    )

    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert corps["bloque"] is None
    assert corps["lots"] >= 1
    session.expire_all()
    travaux = session.scalars(select(AgentJob).where(AgentJob.agent_name == "watch")).all()
    assert travaux
    assert all(travail.payload["donnees_reelles"] is True for travail in travaux)


def test_l_etat_dit_que_la_recherche_par_mot_cle_est_indisponible(session, monkeypatch) -> None:
    """Sans clé de fournisseur, l'état le dit : rien n'est simulé.

    Les **registres publics**, eux, restent disponibles : ils ne demandent
    ni compte ni secret. L'interface doit distinguer les deux.
    """
    from app.core.config import settings

    monkeypatch.setattr(settings, "brave_api_key", "")
    monkeypatch.setattr(settings, "tavily_api_key", "")
    seed(session, MOT_DE_PASSE)

    reponse = client.get("/api/v1/admin/veille", headers=connexion(EMAIL_ADMIN))

    assert reponse.status_code == 200, reponse.text
    recherche = reponse.json()["recherche_web"]
    assert recherche["mot_cle_disponible"] is False
    assert recherche["registres_disponibles"] is True
    assert recherche["fournisseur"] == "REGISTRES"
    assert recherche["disponible"] is True


def test_l_etat_publie_les_competences_suivies_reelles(session) -> None:
    """L'écran propose des compétences qui existent, jamais des codes devinés."""
    seed(session, MOT_DE_PASSE)

    reponse = client.get("/api/v1/admin/veille", headers=connexion(EMAIL_ADMIN))

    assert reponse.status_code == 200, reponse.text
    competences = reponse.json()["competences"]
    assert competences
    codes = {competence["code"] for competence in competences}
    assert "docker" in codes
    for competence in competences:
        assert competence["label"]
        assert competence["category"]
