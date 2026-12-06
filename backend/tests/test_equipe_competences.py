"""Compétences de l'équipe : périmètre, consentement et fidélité du niveau.

L'encadrant lit les compétences de **ses** collaborateurs : sans cette
surface, la fiche d'équipe affichait « Niveau non évalué » alors que le
collaborateur était certifié. Le retrait du consentement suspend la
projection. Le collaborateur et les ressources humaines n'ont pas accès à
cet espace nominatif.

Le contrat reste celui du collaborateur : une compétence déclarée mais non
évaluée ne devient pas une maîtrise parce que l'encadrant la lit.
"""

from datetime import UTC, datetime

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.db import SessionLocal
from app.db.seed import EMPLOYEE_ID, seed
from app.main import app
from app.models import Skill, SkillEstimate, User
from app.models.enums import Role, SkillSource

client = TestClient(app)

MOT_DE_PASSE = "Demo2026!"
MOT_DE_PASSE_INSCRIPTION = "MotDePasse2026!"
EMAIL_ADMIN = "yassine.berrada@workadapt.demo"
EMAIL_EMPLOYE = "soufiane.mechta@workadapt.demo"
EMAIL_MANAGER_A = "ahmed.elfellah@workadapt.demo"
EMAIL_MANAGER_B = "bruno.lacombe@workadapt.demo"
EMAIL_RH = "kawtar.souiyah@workadapt.demo"
EMAIL_COLLABORATEUR = "leonie.girard@workadapt.demo"


# --- Outils du test ---------------------------------------------------------


def connexion(email: str, mot_de_passe: str = MOT_DE_PASSE) -> dict[str, str]:
    reponse = client.post("/api/v1/auth/login", json={"email": email, "password": mot_de_passe})
    assert reponse.status_code == 200, reponse.text
    return {"Authorization": f"Bearer {reponse.json()['access_token']}"}


def entetes_manager_b() -> dict[str, str]:
    return connexion(EMAIL_MANAGER_B, MOT_DE_PASSE_INSCRIPTION)


def creer_compte(email: str, role: Role) -> User:
    """Crée un compte **validé**, comme le ferait l'administrateur."""
    reponse = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": MOT_DE_PASSE_INSCRIPTION,
            "first_name": email.split("@")[0].capitalize(),
            "last_name": "Test",
            "role": role.value,
        },
    )
    assert reponse.status_code == 201, reponse.text
    with SessionLocal() as session:
        compte = session.scalar(select(User).where(User.email == email))
        assert compte is not None
        compte.role_validated_at = datetime.now(UTC)
        session.commit()
        session.expire_all()
        return session.get(User, compte.id)


def affecter(collaborateur: User, encadrant: User) -> None:
    """Affecte l'encadrant direct par la route d'administration."""
    reponse = client.put(
        f"/api/v1/admin/comptes/{collaborateur.id}/encadrant",
        json={"manager_id": str(encadrant.id)},
        headers=connexion(EMAIL_ADMIN),
    )
    assert reponse.status_code == 200, reponse.text


def autoriser_le_partage(entetes: dict[str, str]) -> None:
    reponse = client.put(
        "/api/v1/profil/consentements",
        json={"collect": True, "share_with_supervisor": True},
        headers=entetes,
    )
    assert reponse.status_code == 200, reponse.text


# --- Lecture des compétences de l'équipe ------------------------------------


def test_l_encadrant_voit_les_competences_de_son_equipe(session) -> None:
    """L'encadrant lit les compétences suivies par ses collaborateurs."""
    seed(session, MOT_DE_PASSE)

    reponse = client.get("/api/v1/equipe/competences", headers=connexion(EMAIL_MANAGER_A))

    assert reponse.status_code == 200, reponse.text
    competences = reponse.json()
    assert competences, "l’encadrant doit lire les compétences de son équipe"
    employe = [item for item in competences if item["employee_id"] == EMPLOYEE_ID]
    assert employe
    docker = next(item for item in employe if item["code"] == "docker")
    assert docker["label"] == "Docker"
    assert docker["target"] == 80
    assert docker["source"] in (
        "OBSERVED",
        "DECLARED",
        "EXPOSITION",
        "ASSESSED",
        "CERTIFIED",
    )
    assert docker["confidence"] <= 1.0


def test_le_niveau_verifie_par_l_evaluation_est_visible_de_l_encadrant(session) -> None:
    """Un niveau certifié n'est plus présenté comme « non évalué ».

    C'est le défaut corrigé : l'encadrant lisait « Niveau non évalué » pour
    un collaborateur dont l'épreuve avait établi la maîtrise.
    """
    seed(session, MOT_DE_PASSE)
    skill = session.scalar(select(Skill).where(Skill.code == "angular"))
    assert skill is not None
    estimation = session.scalar(
        select(SkillEstimate).where(
            SkillEstimate.employee_id == EMPLOYEE_ID,
            SkillEstimate.skill_id == skill.id,
        )
    )
    assert estimation is not None
    estimation.level = 70
    estimation.source = SkillSource.CERTIFIED
    estimation.confidence = 0.95
    estimation.last_assessed_at = datetime.now(UTC)
    session.commit()

    reponse = client.get("/api/v1/equipe/competences", headers=connexion(EMAIL_MANAGER_A))

    assert reponse.status_code == 200, reponse.text
    angular = next(
        item
        for item in reponse.json()
        if item["employee_id"] == EMPLOYEE_ID and item["code"] == "angular"
    )
    assert angular["level"] == 70
    assert angular["evaluated"] is True
    assert angular["source"] == "CERTIFIED"
    assert angular["confidence"] == 0.95


def test_une_competence_non_evaluee_n_expose_pas_de_niveau(session) -> None:
    """Une simple exposition ne devient pas un niveau pour l'encadrant."""
    seed(session, MOT_DE_PASSE)
    skill = session.scalar(select(Skill).where(Skill.code == "kubernetes"))
    assert skill is not None
    estimation = session.scalar(
        select(SkillEstimate).where(
            SkillEstimate.employee_id == EMPLOYEE_ID,
            SkillEstimate.skill_id == skill.id,
        )
    )
    assert estimation is not None
    estimation.level = 0
    estimation.source = SkillSource.EXPOSITION
    estimation.last_assessed_at = None
    session.commit()

    reponse = client.get("/api/v1/equipe/competences", headers=connexion(EMAIL_MANAGER_A))

    assert reponse.status_code == 200, reponse.text
    exposition = next(
        item
        for item in reponse.json()
        if item["employee_id"] == EMPLOYEE_ID and item["code"] == "kubernetes"
    )
    assert exposition["level"] is None
    assert exposition["evaluated"] is False


def test_un_encadrant_ne_voit_pas_les_competences_d_un_autre(session) -> None:
    """Les compétences d'un collaborateur ne franchissent pas la frontière d'équipe."""
    seed(session, MOT_DE_PASSE)
    manager_b = creer_compte(EMAIL_MANAGER_B, Role.MANAGER)
    collaborateur = creer_compte(EMAIL_COLLABORATEUR, Role.EMPLOYEE)
    assert collaborateur is not None
    affecter(collaborateur, manager_b)
    entetes_collaborateur = connexion(EMAIL_COLLABORATEUR, MOT_DE_PASSE_INSCRIPTION)
    autoriser_le_partage(entetes_collaborateur)
    declaration = client.patch(
        "/api/v1/profil", json={"tools": ["Docker"]}, headers=entetes_collaborateur
    )
    assert declaration.status_code == 200, declaration.text

    competences_a = client.get("/api/v1/equipe/competences", headers=connexion(EMAIL_MANAGER_A))
    assert competences_a.status_code == 200
    assert all(item["employee_id"] != collaborateur.employee_id for item in competences_a.json())

    competences_b = client.get("/api/v1/equipe/competences", headers=entetes_manager_b())
    assert competences_b.status_code == 200
    assert any(item["employee_id"] == collaborateur.employee_id for item in competences_b.json())


def test_le_retrait_du_consentement_suspend_la_projection(session) -> None:
    """Sans partage explicite, l'encadrant ne lit plus les compétences."""
    seed(session, MOT_DE_PASSE)

    avant = client.get("/api/v1/equipe/competences", headers=connexion(EMAIL_MANAGER_A))
    assert avant.status_code == 200
    assert any(item["employee_id"] == EMPLOYEE_ID for item in avant.json())

    reponse = client.put(
        "/api/v1/profil/consentements",
        json={"collect": True, "share_with_supervisor": False},
        headers=connexion(EMAIL_EMPLOYE),
    )
    assert reponse.status_code == 200, reponse.text

    apres = client.get("/api/v1/equipe/competences", headers=connexion(EMAIL_MANAGER_A))
    assert apres.status_code == 200
    assert apres.json() == []


def test_le_collaborateur_n_accede_pas_aux_competences_d_equipe(session) -> None:
    """Un collaborateur n'a pas d'équipe : cet espace ne lui est pas ouvert."""
    seed(session, MOT_DE_PASSE)

    reponse = client.get("/api/v1/equipe/competences", headers=connexion(EMAIL_EMPLOYE))

    assert reponse.status_code == 403
    assert "encadrant" in reponse.json()["detail"].lower()


def test_les_rh_n_accedent_pas_aux_competences_nominatives(session) -> None:
    """Les ressources humaines ont leurs propres agrégats, pas les noms."""
    seed(session, MOT_DE_PASSE)

    reponse = client.get("/api/v1/equipe/competences", headers=connexion(EMAIL_RH))

    assert reponse.status_code == 403


def test_l_administrateur_voit_toutes_les_competences(session) -> None:
    """L'administrateur de la plateforme conserve l'autorité globale."""
    seed(session, MOT_DE_PASSE)

    reponse = client.get("/api/v1/equipe/competences", headers=connexion(EMAIL_ADMIN))

    assert reponse.status_code == 200
    assert any(item["employee_id"] == EMPLOYEE_ID for item in reponse.json())


def test_un_compte_en_attente_n_accede_pas_aux_competences(session) -> None:
    """Un rôle non validé n'ouvre aucun espace métier."""
    seed(session, MOT_DE_PASSE)
    reponse = client.post(
        "/api/v1/auth/register",
        json={
            "email": "equipe.competences.pending@workadapt.demo",
            "password": MOT_DE_PASSE_INSCRIPTION,
            "first_name": "Equipe",
            "last_name": "Competences",
            "role": "MANAGER",
        },
    )
    assert reponse.status_code == 201, reponse.text
    jetons = reponse.json()

    lecture = client.get(
        "/api/v1/equipe/competences",
        headers={"Authorization": f"Bearer {jetons['access_token']}"},
    )

    assert lecture.status_code == 403
    assert "validation" in lecture.json()["detail"].lower()


# --- Membres de l'équipe ----------------------------------------------------


def test_l_encadrant_lit_les_membres_de_son_equipe(session) -> None:
    """L'encadrant reconnaît ses collaborateurs : le poste et le service."""
    seed(session, MOT_DE_PASSE)

    reponse = client.get("/api/v1/equipe/membres", headers=connexion(EMAIL_MANAGER_A))

    assert reponse.status_code == 200, reponse.text
    membres = reponse.json()
    assert membres
    membre = next(item for item in membres if item["employee_id"] == EMPLOYEE_ID)
    assert membre["full_name"] == "Soufiane Mechta"
    assert membre["department"] == "Ingénierie"
    assert membre["job_title"] == "Développeur serveur"
    assert membre["status"] == "ACTIVE"


def test_un_encadrant_ne_voit_pas_les_membres_d_un_autre(session) -> None:
    """Les membres d'une autre équipe ne franchissent pas la frontière."""
    seed(session, MOT_DE_PASSE)
    manager_b = creer_compte(EMAIL_MANAGER_B, Role.MANAGER)
    collaborateur = creer_compte(EMAIL_COLLABORATEUR, Role.EMPLOYEE)
    assert collaborateur is not None
    affecter(collaborateur, manager_b)

    membres_a = client.get("/api/v1/equipe/membres", headers=connexion(EMAIL_MANAGER_A))
    assert membres_a.status_code == 200
    assert all(item["employee_id"] != collaborateur.employee_id for item in membres_a.json())

    membres_b = client.get("/api/v1/equipe/membres", headers=entetes_manager_b())
    assert membres_b.status_code == 200
    assert any(item["employee_id"] == collaborateur.employee_id for item in membres_b.json())


def test_le_collaborateur_n_accede_pas_aux_membres_de_l_equipe(session) -> None:
    """Un collaborateur n'a pas d'équipe : cet espace ne lui est pas ouvert."""
    seed(session, MOT_DE_PASSE)

    reponse = client.get("/api/v1/equipe/membres", headers=connexion(EMAIL_EMPLOYE))

    assert reponse.status_code == 403


def test_les_rh_n_accedent_pas_aux_membres_de_l_equipe(session) -> None:
    """Les ressources humaines ont leurs propres agrégats, pas les noms."""
    seed(session, MOT_DE_PASSE)

    reponse = client.get("/api/v1/equipe/membres", headers=connexion(EMAIL_RH))

    assert reponse.status_code == 403
