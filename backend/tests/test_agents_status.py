"""État réel des agents : l'API lit la file, elle ne fabrique aucun travail.

Trois exigences :

1. les agents déclarés apparaissent, même sans exécution (`IDLE`) ;
2. un travail réellement déposé se reflète (compteur, statut, identifiant) ;
3. la vue ne livre ni charge utile, ni nom de collaborateur, et reste
   réservée aux rôles d'administration.
"""

from fastapi.testclient import TestClient

from app.core.tenant import contexte_organization
from app.db.seed import organisation_installation, seed
from app.main import app
from app.worker import deposer

client = TestClient(app)

MOT_DE_PASSE = "Demo2026!"
EMAIL_ADMIN = "yassine.berrada@workadapt.demo"
EMAIL_EMPLOYE = "soufiane.mechta@workadapt.demo"

AGENTS_ATTENDUS = {
    "analyst",
    "certifier",
    "examiner",
    "interviewer",
    "lecture_document",
    "trainer",
    "watch",
}


def connexion(email: str) -> dict[str, str]:
    reponse = client.post(
        "/api/v1/auth/login", json={"email": email, "password": MOT_DE_PASSE}
    )
    assert reponse.status_code == 200, reponse.text
    return {"Authorization": f"Bearer {reponse.json()['access_token']}"}


def etat(headers: dict[str, str]) -> dict:
    reponse = client.get("/api/v1/admin/agents/etat", headers=headers)
    assert reponse.status_code == 200, reponse.text
    return reponse.json()


def test_les_agents_declares_apparaissent_au_repos(session) -> None:
    seed(session, MOT_DE_PASSE)

    corps = etat(connexion(EMAIL_ADMIN))

    noms = {agent["name"] for agent in corps["agents"]}
    assert AGENTS_ATTENDUS <= noms
    for agent in corps["agents"]:
        assert agent["status"] in {"IDLE", "PENDING", "RUNNING", "ERROR"}
        # Sans travail, un agent n'affiche aucun faux taux de succès.
        if agent["status"] == "IDLE":
            assert agent["pending"] == 0
            assert agent["running"] == 0
    # La garde de confidentialité est exposée telle qu'elle est configurée.
    assert corps["real_data_allowed"] is False
    assert corps["totals"]["jobs"] == 0


def test_le_declencheur_de_l_analyste_est_le_quotidien(session) -> None:
    seed(session, MOT_DE_PASSE)

    corps = etat(connexion(EMAIL_ADMIN))
    analyste = next(agent for agent in corps["agents"] if agent["name"] == "analyst")
    assert analyste["trigger"] == "QUOTIDIEN"
    assert analyste["model"]


def test_un_travail_reel_change_l_etat_affiche(session) -> None:
    seed(session, MOT_DE_PASSE)
    organisation = organisation_installation(session)
    with contexte_organization(organisation.id):
        travail = deposer(session, agent="analyst", payload={"portee": "synthetique"})
        session.commit()

    corps = etat(connexion(EMAIL_ADMIN))
    analyste = next(agent for agent in corps["agents"] if agent["name"] == "analyst")
    assert analyste["pending"] == 1
    assert analyste["status"] == "PENDING"

    identifiants = {job["id"] for job in corps["jobs"]}
    assert str(travail.id) in identifiants
    # La charge utile n'est jamais exposée.
    assert all("payload" not in job for job in corps["jobs"])


def test_un_collaborateur_ne_voit_pas_l_infrastructure(session) -> None:
    seed(session, MOT_DE_PASSE)

    reponse = client.get("/api/v1/admin/agents/etat", headers=connexion(EMAIL_EMPLOYE))

    assert reponse.status_code == 403
