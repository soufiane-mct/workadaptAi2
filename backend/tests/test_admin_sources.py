"""Vue d'administration des sources de collecte.

L'administrateur surveille l'infrastructure de collecte : un état **agrégé**
par source, sans l'activité nominative d'un collaborateur. Ces tests
verifient que la vue est accessible à l'administrateur, refusée aux autres
rôles, et qu'elle ne livre aucune identité.
"""

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db.seed import EMPLOYEE_ID, seed
from app.main import app
from app.models import DataSource, User
from app.models.enums import CollectionSource, DataSourceStatus

client = TestClient(app)

MOT_DE_PASSE = "Demo2026!"
MOT_DE_PASSE_INSCRIPTION = "MotDePasse2026!"
EMAIL_ADMIN = "yassine.berrada@workadapt.demo"
EMAIL_EMPLOYE = "soufiane.mechta@workadapt.demo"


def connexion(email: str, mot_de_passe: str = MOT_DE_PASSE) -> dict[str, str]:
    reponse = client.post("/api/v1/auth/login", json={"email": email, "password": mot_de_passe})
    assert reponse.status_code == 200, reponse.text
    return {"Authorization": f"Bearer {reponse.json()['access_token']}"}


def test_l_administrateur_voit_l_etat_agrege_des_sources(session) -> None:
    seed(session, MOT_DE_PASSE)

    reponse = client.get("/api/v1/admin/sources", headers=connexion(EMAIL_ADMIN))

    assert reponse.status_code == 200
    sources = reponse.json()
    assert len(sources) == 4
    codes = {source["code"] for source in sources}
    assert codes == {"COLLECTOR", "CONNECTED_APP", "CV", "INTERVIEW"}
    for source in sources:
        assert source["owners"] == 1
        assert source["records"] == 12
        assert source["status"] in {"CONNECTED", "PARTIAL", "NOT_CONNECTED"}


def test_la_vue_agregee_ne_livre_aucune_identite(session) -> None:
    """La vue d'administration décrit l'infrastructure, pas les personnes."""
    seed(session, MOT_DE_PASSE)

    reponse = client.get("/api/v1/admin/sources", headers=connexion(EMAIL_ADMIN))

    assert reponse.status_code == 200
    corps = reponse.text
    assert EMPLOYEE_ID not in corps
    assert "soufiane" not in corps.lower()
    assert "email" not in corps.lower()
    for source in reponse.json():
        assert "employee_id" not in source


def test_une_source_partiellement_equipee_est_partielle(session) -> None:
    """Un seul équipement connecté suffit à rendre la source partielle."""
    seed(session, MOT_DE_PASSE)
    session.add(
        DataSource(
            employee_id="emp-0002",
            code=CollectionSource.COLLECTOR,
            label="Collecteur local",
            description="Activité de bureau observée",
            status=DataSourceStatus.NOT_CONNECTED,
            records=0,
        )
    )
    session.commit()

    reponse = client.get("/api/v1/admin/sources", headers=connexion(EMAIL_ADMIN))

    assert reponse.status_code == 200
    collecteur = next(source for source in reponse.json() if source["code"] == "COLLECTOR")
    assert collecteur["status"] == "PARTIAL"
    assert collecteur["owners"] == 2
    assert collecteur["records"] == 12


def test_un_collaborateur_n_accede_pas_a_la_vue_plateforme(session) -> None:
    seed(session, MOT_DE_PASSE)

    reponse = client.get("/api/v1/admin/sources", headers=connexion(EMAIL_EMPLOYE))

    assert reponse.status_code == 403


def test_un_compte_en_attente_n_accede_pas_a_la_vue_plateforme(session) -> None:
    seed(session, MOT_DE_PASSE)
    reponse = client.post(
        "/api/v1/auth/register",
        json={
            "email": "sources.pending@workadapt.demo",
            "password": MOT_DE_PASSE_INSCRIPTION,
            "first_name": "Sources",
            "last_name": "Pending",
            "role": "ADMIN",
        },
    )
    assert reponse.status_code == 201, reponse.text
    jetons = reponse.json()

    lecture = client.get(
        "/api/v1/admin/sources",
        headers={"Authorization": f"Bearer {jetons['access_token']}"},
    )

    assert lecture.status_code == 403
    assert "validation" in lecture.json()["detail"].lower()


def test_la_vue_plateforme_ignore_les_comptes_refuses(session) -> None:
    """Un compte refusé n'est plus un équipement de collecte actif."""
    seed(session, MOT_DE_PASSE)
    compte = session.scalar(select(User).where(User.email == EMAIL_EMPLOYE))
    assert compte is not None
    compte.is_active = False
    session.commit()

    reponse = client.get("/api/v1/admin/sources", headers=connexion(EMAIL_ADMIN))

    assert reponse.status_code == 200
    for source in reponse.json():
        assert source["owners"] == 1
