"""Profil, consentements et compétences du collaborateur connecté."""

from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.db.seed import EMPLOYEE_ID, seed
from app.main import app
from app.models import (
    AuditEntry,
    Consent,
    ConsentEvent,
    EmployeeProfile,
    Skill,
    SkillEstimate,
    SkillGap,
)

client = TestClient(app)

MOT_DE_PASSE = "Demo2026!"
MOT_DE_PASSE_INSCRIPTION = "MotDePasse2026!"


def connexion(email: str = "soufiane.mechta@workadapt.demo") -> dict[str, str]:
    reponse = client.post("/api/v1/auth/login", json={"email": email, "password": MOT_DE_PASSE})
    assert reponse.status_code == 200, reponse.text
    return {"Authorization": f"Bearer {reponse.json()['access_token']}"}


def test_profil_du_collaborateur_connecte(session) -> None:
    seed(session, MOT_DE_PASSE)

    reponse = client.get("/api/v1/profil", headers=connexion())

    assert reponse.status_code == 200
    corps = reponse.json()
    assert corps["employee_id"] == EMPLOYEE_ID
    assert corps["first_name"] == "Soufiane"
    assert corps["last_name"] == "Mechta"
    assert corps["department"] == "Ingénierie"
    assert corps["onboarding_completed_at"] is not None


def test_modification_du_profil_par_le_collaborateur(session) -> None:
    seed(session, MOT_DE_PASSE)

    reponse = client.patch(
        "/api/v1/profil",
        json={"job_title": "Développeur backend", "goals": "Renforcer l'industrialisation."},
        headers=connexion(),
    )

    assert reponse.status_code == 200
    assert reponse.json()["job_title"] == "Développeur backend"

    session.expire_all()
    profil = session.scalar(select(EmployeeProfile))
    assert profil is not None
    assert profil.job_title == "Développeur backend"


def test_espace_profil_reserve_aux_collaborateurs(session) -> None:
    seed(session, MOT_DE_PASSE)

    reponse = client.get("/api/v1/profil", headers=connexion("kawtar.souiyah@workadapt.demo"))

    assert reponse.status_code == 403
    assert "collaborateurs" in reponse.json()["detail"]


def test_espace_profil_exige_une_session(session) -> None:
    reponse = client.get("/api/v1/profil")

    assert reponse.status_code == 401


def test_consentements_lus_du_collaborateur(session) -> None:
    seed(session, MOT_DE_PASSE)

    reponse = client.get("/api/v1/profil/consentements", headers=connexion())

    assert reponse.status_code == 200
    corps = reponse.json()
    assert corps["employee_id"] == EMPLOYEE_ID
    assert corps["collect"] is True
    assert corps["share_with_supervisor"] is True


def test_retrait_du_consentement_suspend_la_collecte(session) -> None:
    seed(session, MOT_DE_PASSE)

    reponse = client.put(
        "/api/v1/profil/consentements",
        json={"collect": False, "reason": "Retrait"},
        headers=connexion(),
    )

    assert reponse.status_code == 200
    assert reponse.json()["collect"] is False

    session.expire_all()
    consentement = session.scalar(select(Consent).where(Consent.employee_id == EMPLOYEE_ID))
    assert consentement is not None
    assert consentement.collect is False


def test_partage_superviseur_est_revovable_independamment(session) -> None:
    seed(session, MOT_DE_PASSE)

    reponse = client.put(
        "/api/v1/profil/consentements",
        json={"share_with_supervisor": False},
        headers=connexion(),
    )

    assert reponse.status_code == 200
    corps = reponse.json()
    assert corps["share_with_supervisor"] is False
    assert corps["collect"] is True


def test_changement_de_consentement_produit_un_evenement_et_un_audit(session) -> None:
    seed(session, MOT_DE_PASSE)

    client.put(
        "/api/v1/profil/consentements",
        json={"collect": False, "reason": "Demande du collaborateur"},
        headers=connexion(),
    )

    evenement = session.scalar(select(ConsentEvent).order_by(ConsentEvent.changed_at.desc()))
    entree = session.scalar(
        select(AuditEntry).where(AuditEntry.action == "Modification des consentements")
    )
    assert evenement is not None
    assert evenement.employee_id == EMPLOYEE_ID
    assert evenement.reason == "Demande du collaborateur"
    assert entree is not None


def test_competences_et_ecarts_du_collaborateur(session) -> None:
    seed(session, MOT_DE_PASSE)

    reponse = client.get("/api/v1/profil/competences", headers=connexion())

    assert reponse.status_code == 200
    corps = reponse.json()
    assert corps["employee_id"] == EMPLOYEE_ID
    assert len(corps["skills"]) == 6
    assert len(corps["gaps"]) == 6
    assert {gap["skill_code"] for gap in corps["gaps"]} >= {"docker", "cicd", "kubernetes"}


def test_ecart_calcule_par_postgres_et_non_recalcule(session) -> None:
    seed(session, MOT_DE_PASSE)

    reponse = client.get("/api/v1/profil/ecarts", headers=connexion())

    ecarts = reponse.json()
    docker = next(ecart for ecart in ecarts if ecart["skill_code"] == "docker")
    assert docker["current_level"] == 45
    assert docker["target_level"] == 80
    assert docker["gap"] == 35
    assert docker["priority"] == "HIGH"


def test_competences_ne_exposent_pas_un_autre_collaborateur(session, valider) -> None:
    seed(session, MOT_DE_PASSE)
    inscription = client.post(
        "/api/v1/auth/register",
        json={
            "email": "yanis.benali@workadapt.demo",
            "password": MOT_DE_PASSE_INSCRIPTION,
            "first_name": "Yanis",
            "last_name": "Benali",
            "role": "EMPLOYEE",
        },
    )
    valider("yanis.benali@workadapt.demo")
    jeton = inscription.json()["access_token"]

    reponse = client.get("/api/v1/profil/competences", headers={"Authorization": f"Bearer {jeton}"})

    assert reponse.status_code == 200
    corps = reponse.json()
    assert corps["skills"] == []
    assert corps["gaps"] == []


def test_competences_ne_englobrent_que_le_propre_collaborateur(session) -> None:
    seed(session, MOT_DE_PASSE)

    reponse = client.get("/api/v1/profil/competences", headers=connexion())

    session.expire_all()
    total = session.scalar(select(func.count()).select_from(SkillEstimate))
    competences = session.scalar(select(func.count()).select_from(Skill))
    ecarts = session.scalar(select(func.count()).select_from(SkillGap))
    assert total == 6
    assert competences == 6
    assert ecarts == 6
    assert len(reponse.json()["skills"]) == total
    assert len(reponse.json()["gaps"]) == ecarts
