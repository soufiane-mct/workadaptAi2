"""Résultats d'évaluation de l'équipe : périmètre et cloisonnement.

L'encadrant lit les résultats de **ses** collaborateurs, jamais ceux d'un
autre encadrant. Le retrait du consentement suspend la projection
nominative. Le collaborateur n'a pas d'équipe et les ressources humaines ont
leurs propres agrégats : ni l'un ni l'autre n'accède à cet espace.
"""

import uuid
from datetime import UTC, datetime

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.db import SessionLocal
from app.db.seed import EMPLOYEE_ID, seed
from app.main import app
from app.models import Consent, Evaluation, EvaluationRecord, TrainingRequest, User
from app.models.enums import EvaluationMethod, EvaluationStatus, Role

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


def creer_un_resultat(session, employee_id: str, request_id: str) -> Evaluation:
    """Épreuve corrigée, adossée à une véritable demande de formation."""
    epreuve = Evaluation(
        request_id=uuid.UUID(request_id),
        employee_id=employee_id,
        method=EvaluationMethod.KNOWLEDGE_TEST,
        status=EvaluationStatus.CORRIGEE,
        document={},
        answers={},
        duration_minutes=30,
        submitted_at=datetime.now(UTC),
    )
    session.add(epreuve)
    session.flush()
    session.add(
        EvaluationRecord(
            evaluation_id=epreuve.id,
            request_id=uuid.UUID(request_id),
            employee_id=employee_id,
            score=82.0,
            passed=True,
            blocking_failures=[],
            criterion_results=[],
            report={
                "id": f"rep-{epreuve.id}",
                "evaluationId": str(epreuve.id),
                "requestId": request_id,
                "method": EvaluationMethod.KNOWLEDGE_TEST.value,
                "score": 82.0,
                "passScore": 75,
                "decision": "REUSSI",
                "criteria": [],
                "strengths": [],
                "gaps": [],
                "blocking": [],
                "feedback": [],
                "levelBefore": 45,
                "levelAfter": 82,
                "recommendations": [],
                "at": datetime.now(UTC).isoformat(),
                "attempt": 1,
            },
            corrected_at=datetime.now(UTC),
        )
    )
    session.commit()
    return epreuve


def demander_un_parcours(entetes: dict[str, str]) -> dict:
    """Demande un parcours pour l'écart d'une compétence du collaborateur."""
    declaration = client.patch("/api/v1/profil", json={"tools": ["Docker"]}, headers=entetes)
    assert declaration.status_code == 200, declaration.text
    ecarts = client.get("/api/v1/profil/ecarts", headers=entetes)
    assert ecarts.status_code == 200, ecarts.text
    ecart = next(item for item in ecarts.json() if item["skill_code"] == "docker")
    reponse = client.post(
        "/api/v1/formations/demandes",
        json={
            "gap_id": ecart["id"],
            "format": "PRACTICAL",
            "justification": "Combler l’écart constaté sur le poste.",
        },
        headers=entetes,
    )
    assert reponse.status_code == 201, reponse.text
    return reponse.json()


# --- Lecture de l'équipe ----------------------------------------------------


def test_l_encadrant_voit_les_resultats_de_son_equipe(session) -> None:
    """L'encadrant lit le score et la décision de ses collaborateurs."""
    seed(session, MOT_DE_PASSE)
    collaborator = session.scalar(select(User).where(User.employee_id == EMPLOYEE_ID))
    assert collaborator is not None
    demande = session.scalar(
        select(TrainingRequest).where(TrainingRequest.employee_id == EMPLOYEE_ID)
    )
    assert demande is not None
    creer_un_resultat(session, EMPLOYEE_ID, str(demande.id))

    reponse = client.get("/api/v1/evaluations/equipe", headers=connexion(EMAIL_MANAGER_A))

    assert reponse.status_code == 200
    resultats = reponse.json()
    assert resultats, "l’encadrant doit lire au moins le résultat créé"
    resultat = next(item for item in resultats if item["employee_id"] == EMPLOYEE_ID)
    assert resultat["employee_name"] == "Soufiane Mechta"
    assert resultat["score"] == 82.0
    assert resultat["passed"] is True
    assert resultat["decision"] == "REUSSI"
    assert resultat["method"] == "KNOWLEDGE_TEST"
    assert resultat["report"]["levelAfter"] == 82


def test_un_encadrant_ne_voit_pas_les_resultats_d_un_autre(session) -> None:
    """Le résultat d'un collaborateur ne franchit pas la frontière d'équipe."""
    seed(session, MOT_DE_PASSE)
    manager_b = creer_compte(EMAIL_MANAGER_B, Role.MANAGER)
    collaborateur = creer_compte(EMAIL_COLLABORATEUR, Role.EMPLOYEE)
    assert collaborateur is not None
    affecter(collaborateur, manager_b)
    entetes_collaborateur = connexion(EMAIL_COLLABORATEUR, MOT_DE_PASSE_INSCRIPTION)
    autoriser_le_partage(entetes_collaborateur)
    demande = demander_un_parcours(entetes_collaborateur)
    creer_un_resultat(session, collaborateur.employee_id, demande["id"])

    resultats_a = client.get("/api/v1/evaluations/equipe", headers=connexion(EMAIL_MANAGER_A))
    assert resultats_a.status_code == 200
    assert all(item["employee_id"] != collaborateur.employee_id for item in resultats_a.json())

    resultats_b = client.get("/api/v1/evaluations/equipe", headers=entetes_manager_b())
    assert resultats_b.status_code == 200
    assert any(item["employee_id"] == collaborateur.employee_id for item in resultats_b.json())


def test_le_retrait_du_consentement_suspend_le_resultat(session) -> None:
    """Sans partage explicite, l'encadrant ne lit plus le résultat."""
    seed(session, MOT_DE_PASSE)
    collaborateur = session.scalar(select(User).where(User.employee_id == EMPLOYEE_ID))
    assert collaborateur is not None
    demande = session.scalar(
        select(TrainingRequest).where(TrainingRequest.employee_id == EMPLOYEE_ID)
    )
    assert demande is not None
    creer_un_resultat(session, EMPLOYEE_ID, str(demande.id))

    avant = client.get("/api/v1/evaluations/equipe", headers=connexion(EMAIL_MANAGER_A))
    assert avant.status_code == 200
    assert any(item["employee_id"] == EMPLOYEE_ID for item in avant.json())

    entetes_collaborateur = connexion(EMAIL_EMPLOYE)
    reponse = client.put(
        "/api/v1/profil/consentements",
        json={"collect": True, "share_with_supervisor": False},
        headers=entetes_collaborateur,
    )
    assert reponse.status_code == 200, reponse.text

    apres = client.get("/api/v1/evaluations/equipe", headers=connexion(EMAIL_MANAGER_A))
    assert apres.status_code == 200
    assert apres.json() == []


def test_le_collegiabeur_n_accede_pas_aux_resultats_d_equipe(session) -> None:
    """Un collaborateur n'a pas d'équipe : cet espace ne lui est pas ouvert."""
    seed(session, MOT_DE_PASSE)

    reponse = client.get("/api/v1/evaluations/equipe", headers=connexion(EMAIL_EMPLOYE))

    assert reponse.status_code == 403
    assert "encadrant" in reponse.json()["detail"].lower()


def test_les_rh_n_accedent_pas_aux_resultats_nominatifs(session) -> None:
    """Les ressources humaines ont leurs propres agrégats, pas les noms."""
    seed(session, MOT_DE_PASSE)

    reponse = client.get("/api/v1/evaluations/equipe", headers=connexion(EMAIL_RH))

    assert reponse.status_code == 403


def test_l_administrateur_voit_tous_les_resultats(session) -> None:
    """L'administrateur de la plateforme conserve l'autorité globale."""
    seed(session, MOT_DE_PASSE)
    demande = session.scalar(
        select(TrainingRequest).where(TrainingRequest.employee_id == EMPLOYEE_ID)
    )
    assert demande is not None
    creer_un_resultat(session, EMPLOYEE_ID, str(demande.id))

    reponse = client.get("/api/v1/evaluations/equipe", headers=connexion(EMAIL_ADMIN))

    assert reponse.status_code == 200
    assert any(item["employee_id"] == EMPLOYEE_ID for item in reponse.json())


def test_un_compte_en_attente_n_accede_pas_aux_resultats(session) -> None:
    """Un rôle non validé n'ouvre aucun espace métier."""
    seed(session, MOT_DE_PASSE)
    reponse = client.post(
        "/api/v1/auth/register",
        json={
            "email": "equipe.pending@workadapt.demo",
            "password": MOT_DE_PASSE_INSCRIPTION,
            "first_name": "Equipe",
            "last_name": "Pending",
            "role": "MANAGER",
        },
    )
    assert reponse.status_code == 201, reponse.text
    jetons = reponse.json()

    lecture = client.get(
        "/api/v1/evaluations/equipe",
        headers={"Authorization": f"Bearer {jetons['access_token']}"},
    )

    assert lecture.status_code == 403
    assert "validation" in lecture.json()["detail"].lower()


def test_seule_une_epreuve_corrigee_est_un_resultat(session) -> None:
    """Une épreuve en cours n'a ni score, ni décision : ce n'est pas un résultat."""
    seed(session, MOT_DE_PASSE)
    demande = session.scalar(
        select(TrainingRequest).where(TrainingRequest.employee_id == EMPLOYEE_ID)
    )
    assert demande is not None
    session.add(
        Evaluation(
            request_id=demande.id,
            employee_id=EMPLOYEE_ID,
            method=EvaluationMethod.TECHNICAL_CHALLENGE,
            status=EvaluationStatus.EN_COURS,
            document={},
            answers={},
            duration_minutes=30,
        )
    )
    session.commit()

    reponse = client.get("/api/v1/evaluations/equipe", headers=connexion(EMAIL_MANAGER_A))

    assert reponse.status_code == 200
    for resultat in reponse.json():
        assert resultat["score"] is not None
        assert resultat["decision"] is not None
        assert resultat["method"] != EvaluationMethod.TECHNICAL_CHALLENGE.value


def test_le_consentement_de_partage_est_joint_a_la_lecture(session) -> None:
    """Le filtre de partage porte sur l'état réel du consentement."""
    seed(session, MOT_DE_PASSE)
    consentement = session.scalar(select(Consent).where(Consent.employee_id == EMPLOYEE_ID))
    assert consentement is not None
    assert consentement.share_with_supervisor is True
