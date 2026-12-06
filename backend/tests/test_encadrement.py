"""Encadrement direct : cloisonnement des espaces de supervision.

Un collaborateur a **au plus un** encadrant direct (`users.manager_id`). Un
encadrant n'accède qu'aux données de **ses** collaborateurs : ni la file de
validation, ni le suivi d'équipe, ni la lecture nominative d'une demande, ni
les certificats, ni les notifications d'un collaborateur d'un autre
encadrant.

Ces tests vérifient l'absence de fuite **entre encadrants** — le risque réel
— et le cas d'un collaborateur sans encadrant affecté, qui n'appartient à
aucune équipe.

Le rôle canonique reste `MANAGER` : il n'existe aucun rôle `SUPERVISOR`.
"""

import uuid
from datetime import UTC, datetime

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.db import SessionLocal
from app.db.seed import EMPLOYEE_ID, seed
from app.main import app
from app.models import Certificate, Evaluation, Notification, TrainingRequest, User
from app.models.enums import AppNotificationType, EvaluationMethod, Role

client = TestClient(app)

MOT_DE_PASSE = "Demo2026!"
MOT_DE_PASSE_INSCRIPTION = "MotDePasse2026!"
EMAIL_ADMIN = "yassine.berrada@workadapt.demo"
EMAIL_EMPLOYE = "soufiane.mechta@workadapt.demo"
EMAIL_MANAGER_A = "ahmed.elfellah@workadapt.demo"
EMAIL_MANAGER_B = "bruno.lacombe@workadapt.demo"
EMAIL_COLLABORATEUR = "leonie.girard@workadapt.demo"
EMAIL_SANS_ENCADRANT = "sacha.ndiaye@workadapt.demo"


# --- Outils du test ---------------------------------------------------------


def connexion(email: str = EMAIL_EMPLOYE, mot_de_passe: str = MOT_DE_PASSE) -> dict[str, str]:
    reponse = client.post("/api/v1/auth/login", json={"email": email, "password": mot_de_passe})
    assert reponse.status_code == 200, reponse.text
    return {"Authorization": f"Bearer {reponse.json()['access_token']}"}


def entetes_manager_b() -> dict[str, str]:
    """Session du second encadrant, créé pour le test."""
    return connexion(EMAIL_MANAGER_B, MOT_DE_PASSE_INSCRIPTION)


def entetes_admin() -> dict[str, str]:
    return connexion(EMAIL_ADMIN)


def creer_compte(email: str, role: Role, *, mot_de_passe: str = MOT_DE_PASSE_INSCRIPTION) -> User:
    """Crée un compte **validé**, comme le ferait l'administrateur.

    Le rôle demandé est enregistré puis validé : le compte est utilisable
    dans son espace métier, comme dans la réalité.
    """
    reponse = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": mot_de_passe,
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


def affecter(collaborateur: User, encadrant: User | None) -> dict:
    """Affecte l'encadrant direct par la route d'administration."""
    reponse = client.put(
        f"/api/v1/admin/comptes/{collaborateur.id}/encadrant",
        json={"manager_id": str(encadrant.id) if encadrant is not None else None},
        headers=entetes_admin(),
    )
    assert reponse.status_code == 200, reponse.text
    return reponse.json()


def autoriser_le_partage(entetes: dict[str, str]) -> None:
    """Le collaborateur consent explicitement au partage avec son encadrant."""
    reponse = client.put(
        "/api/v1/profil/consentements",
        json={"collect": True, "share_with_supervisor": True},
        headers=entetes,
    )
    assert reponse.status_code == 200, reponse.text


def demander_un_parcours(entetes: dict[str, str], code: str = "docker") -> dict:
    """Demande un parcours pour l'écart d'une compétence du collaborateur.

    Le collaborateur déclare d'abord l'outil : la déclaration produit un écart
    vérifié, seul écart qui justifie un parcours.
    """
    declaration = client.patch("/api/v1/profil", json={"tools": ["Docker"]}, headers=entetes)
    assert declaration.status_code == 200, declaration.text
    ecarts = client.get("/api/v1/profil/ecarts", headers=entetes)
    assert ecarts.status_code == 200, ecarts.text
    ecart = next(item for item in ecarts.json() if item["skill_code"] == code)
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


def creer_un_certificat(session, employee_id: str, request_id: str) -> Certificate:
    """Certificat adossé à une véritable demande de formation."""
    evaluation = Evaluation(
        request_id=uuid.UUID(request_id),
        employee_id=employee_id,
        method=EvaluationMethod.KNOWLEDGE_TEST,
        document={},
        answers={},
        duration_minutes=30,
    )
    session.add(evaluation)
    session.flush()
    certificat = Certificate(
        request_id=uuid.UUID(request_id),
        evaluation_id=evaluation.id,
        employee_id=employee_id,
        formation_title="Conteneurisation",
        skill_label="Docker",
        method=EvaluationMethod.KNOWLEDGE_TEST,
        format="PRACTICAL",
        score=90.0,
        level_before=30,
        level_after=80,
        criteria=[],
        serial=f"WA-TEST-{employee_id}",
    )
    session.add(certificat)
    session.commit()
    return certificat


# --- Le rattachement --------------------------------------------------------


def test_le_seed_rattache_le_collaborateur_a_son_encadrant(session) -> None:
    """Le jeu de démonstration porte un rattachement explicite."""
    seed(session, MOT_DE_PASSE)

    collaborateur = session.scalar(select(User).where(User.employee_id == EMPLOYEE_ID))
    encadrant = session.scalar(select(User).where(User.role == Role.MANAGER))

    assert collaborateur is not None
    assert encadrant is not None
    assert collaborateur.manager_id == encadrant.id


def test_le_role_d_encadrement_est_le_role_canonique_manager() -> None:
    """`MANAGER` est le rôle de l'encadrement : aucun rôle `SUPERVISOR`."""
    valeurs = {role.value for role in Role}

    assert "MANAGER" in valeurs
    assert "SUPERVISOR" not in valeurs


def test_un_collaborateur_n_a_au_plus_qu_un_encadrant_direct(session) -> None:
    """La colonne est unique : une nouvelle affectation remplace l'ancienne."""
    seed(session, MOT_DE_PASSE)
    manager_a = session.scalar(select(User).where(User.email == EMAIL_MANAGER_A))
    manager_b = creer_compte(EMAIL_MANAGER_B, Role.MANAGER)
    collaborateur = session.scalar(select(User).where(User.employee_id == EMPLOYEE_ID))
    assert manager_a is not None
    assert collaborateur is not None

    affecter(collaborateur, manager_b)
    session.expire_all()
    assert session.get(User, collaborateur.id).manager_id == manager_b.id

    affecter(collaborateur, manager_a)
    session.expire_all()
    assert session.get(User, collaborateur.id).manager_id == manager_a.id


def test_l_administrateur_refuse_un_encadrant_invalide(session) -> None:
    """Seul un compte `MANAGER` validé peut être désigné encadrant."""
    seed(session, MOT_DE_PASSE)
    collaborateur = session.scalar(select(User).where(User.employee_id == EMPLOYEE_ID))
    assert collaborateur is not None

    compte_employe = creer_compte("pas.un.encadrant@workadapt.demo", Role.EMPLOYEE)
    reponse = client.put(
        f"/api/v1/admin/comptes/{collaborateur.id}/encadrant",
        json={"manager_id": str(compte_employe.id)},
        headers=entetes_admin(),
    )

    assert reponse.status_code == 409
    assert "MANAGER" in reponse.json()["detail"]


def test_l_administrateur_refuse_d_affecter_un_encadrant_a_un_collaborateur(session) -> None:
    """Un encadrant n'est pas un collaborateur : le rôle du compte estinel."""
    seed(session, MOT_DE_PASSE)
    manager = session.scalar(select(User).where(User.email == EMAIL_MANAGER_A))
    assert manager is not None

    reponse = client.put(
        f"/api/v1/admin/comptes/{manager.id}/encadrant",
        json={"manager_id": str(manager.id)},
        headers=entetes_admin(),
    )

    assert reponse.status_code == 409


def test_l_affectation_est_reservee_a_l_administrateur(session) -> None:
    """Ni un encadrant ni un collaborateur ne peuvent affecter un encadrant."""
    seed(session, MOT_DE_PASSE)
    collaborateur = session.scalar(select(User).where(User.employee_id == EMPLOYEE_ID))
    manager = session.scalar(select(User).where(User.email == EMAIL_MANAGER_A))
    assert collaborateur is not None
    assert manager is not None

    for entetes in (connexion(EMAIL_MANAGER_A), connexion(EMAIL_EMPLOYE)):
        reponse = client.put(
            f"/api/v1/admin/comptes/{collaborateur.id}/encadrant",
            json={"manager_id": str(manager.id)},
            headers=entetes,
        )
        assert reponse.status_code == 403, reponse.text

    par_admin = client.put(
        f"/api/v1/admin/comptes/{collaborateur.id}/encadrant",
        json={"manager_id": str(manager.id)},
        headers=entetes_admin(),
    )
    assert par_admin.status_code == 200


# --- Le cloisonnement entre encadrants ---------------------------------------


def test_un_encadrant_ne_voit_pas_la_file_de_validation_d_un_autre(session) -> None:
    """La file de validation est restreinte à l'équipe de l'encadrant."""
    seed(session, MOT_DE_PASSE)
    manager_b = creer_compte(EMAIL_MANAGER_B, Role.MANAGER)
    collaborateur = creer_compte(EMAIL_COLLABORATEUR, Role.EMPLOYEE)
    assert manager_b is not None
    assert collaborateur is not None

    affecter(collaborateur, manager_b)
    entetes_collaborateur = connexion(EMAIL_COLLABORATEUR, MOT_DE_PASSE_INSCRIPTION)
    demande = demander_un_parcours(entetes_collaborateur)

    file_a = client.get("/api/v1/formations/validations", headers=connexion(EMAIL_MANAGER_A))
    assert file_a.status_code == 200
    assert all(item["id"] != demande["id"] for item in file_a.json())

    file_b = client.get("/api/v1/formations/validations", headers=entetes_manager_b())
    assert file_b.status_code == 200
    assert any(item["id"] == demande["id"] for item in file_b.json())


def test_un_encadrant_ne_decide_pas_sur_la_demande_d_un_autre(session) -> None:
    """La décision est refusée hors équipe : l'encadrant ne peut rien décider."""
    seed(session, MOT_DE_PASSE)
    manager_b = creer_compte(EMAIL_MANAGER_B, Role.MANAGER)
    collaborateur = creer_compte(EMAIL_COLLABORATEUR, Role.EMPLOYEE)
    assert collaborateur is not None

    affecter(collaborateur, manager_b)
    entetes_collaborateur = connexion(EMAIL_COLLABORATEUR, MOT_DE_PASSE_INSCRIPTION)
    demande = demander_un_parcours(entetes_collaborateur)

    decision = client.post(
        f"/api/v1/formations/demandes/{demande['id']}/decision",
        json={"decision": "APPROVE", "note": "Parcours validé."},
        headers=connexion(EMAIL_MANAGER_A),
    )

    assert decision.status_code == 403
    assert "équipe" in decision.json()["detail"].lower()


def test_un_encadrant_ne_lit_pas_la_demande_d_un_collaborateur_d_un_autre(session) -> None:
    """La lecture nominative par identifiant est cloisonnée elle aussi."""
    seed(session, MOT_DE_PASSE)
    manager_b = creer_compte(EMAIL_MANAGER_B, Role.MANAGER)
    collaborateur = creer_compte(EMAIL_COLLABORATEUR, Role.EMPLOYEE)
    assert collaborateur is not None

    affecter(collaborateur, manager_b)
    entetes_collaborateur = connexion(EMAIL_COLLABORATEUR, MOT_DE_PASSE_INSCRIPTION)
    demande = demander_un_parcours(entetes_collaborateur)
    entetes_manager_a = connexion(EMAIL_MANAGER_A)

    for chemin in (
        f"/api/v1/formations/demandes/{demande['id']}",
        f"/api/v1/formations/demandes/{demande['id']}/programme",
        f"/api/v1/formations/demandes/{demande['id']}/progression",
        f"/api/v1/formations/demandes/{demande['id']}/preuves",
    ):
        reponse = client.get(chemin, headers=entetes_manager_a)
        assert reponse.status_code == 403, f"{chemin} : {reponse.text}"


def test_un_encadrant_ne_suit_pas_la_equipe_d_un_autre(session) -> None:
    """La projection d'équipe est restreinte aux collaborateurs directs."""
    seed(session, MOT_DE_PASSE)
    manager_b = creer_compte(EMAIL_MANAGER_B, Role.MANAGER)
    collaborateur = creer_compte(EMAIL_COLLABORATEUR, Role.EMPLOYEE)
    assert collaborateur is not None

    affecter(collaborateur, manager_b)
    entetes_collaborateur = connexion(EMAIL_COLLABORATEUR, MOT_DE_PASSE_INSCRIPTION)
    autoriser_le_partage(entetes_collaborateur)
    demande = demander_un_parcours(entetes_collaborateur)

    equipe_a = client.get("/api/v1/formations/equipe", headers=connexion(EMAIL_MANAGER_A))
    assert equipe_a.status_code == 200
    assert all(item["id"] != demande["id"] for item in equipe_a.json())

    equipe_b = client.get("/api/v1/formations/equipe", headers=entetes_manager_b())
    assert equipe_b.status_code == 200
    assert any(item["id"] == demande["id"] for item in equipe_b.json())


def test_le_suivi_d_equipe_expose_la_progression_reelle(session) -> None:
    """Le suivi d'encadrement lit la progression, pas une estimation.

    Défaut corrigé : la liste d'équipe renvoyait toujours `progress_percent`
    à 0, sans unités ni minutes. L'encadrant lisait « 0 % », « 0 / 0 » et
    « 0 h » pour un parcours terminé à 100 %, et « — » pour un score
    d'épreuve pourtant corrigé.
    """
    seed(session, MOT_DE_PASSE)

    equipe = client.get("/api/v1/formations/equipe", headers=connexion(EMAIL_MANAGER_A))
    assert equipe.status_code == 200, equipe.text
    parcours = equipe.json()
    assert parcours, "le jeu de démonstration comporte un parcours d'équipe"

    termine = next(item for item in parcours if item["status"] == "COMPLETED")
    assert termine["progress_percent"] == 100, "un parcours terminé est à 100 %"
    assert termine["units_total"] > 0, "le parcours expose ses unités"
    assert termine["units_done"] == termine["units_total"], "toutes les unités sont terminées"
    assert termine["minutes_spent"] > 0, "le temps de curriculum validé est restitué"
    assert termine["evaluation_score"] is not None, "la dernière épreuve corrigée a un score"
    assert termine["evaluation_passed"] is True, "la dernière épreuve corrigée est une réussite"

    # Une demande qui n'a pas encore de parcours ne prétend rien.
    en_attente = [item for item in parcours if item["status"] == "PENDING"]
    for item in en_attente:
        assert item["progress_percent"] == 0
        assert item["units_done"] == 0, "aucune unité n'est terminée avant le démarrage"
        assert item["minutes_spent"] == 0, "aucun temps n'est crédité avant le démarrage"
        assert item["evaluation_score"] is None


def test_un_encadrant_ne_voit_pas_les_certificats_d_un_autre(session) -> None:
    """Un certificat n'est visible que par l'encadrant du collaborateur."""
    seed(session, MOT_DE_PASSE)
    manager_b = creer_compte(EMAIL_MANAGER_B, Role.MANAGER)
    collaborateur = creer_compte(EMAIL_COLLABORATEUR, Role.EMPLOYEE)
    assert collaborateur is not None

    affecter(collaborateur, manager_b)
    entetes_collaborateur = connexion(EMAIL_COLLABORATEUR, MOT_DE_PASSE_INSCRIPTION)
    autoriser_le_partage(entetes_collaborateur)
    demande = demander_un_parcours(entetes_collaborateur)
    creer_un_certificat(session, collaborateur.employee_id, demande["id"])

    certificats_a = client.get(
        "/api/v1/evaluations/certificats", headers=connexion(EMAIL_MANAGER_A)
    )
    assert certificats_a.status_code == 200
    assert all(item["employee_id"] != collaborateur.employee_id for item in certificats_a.json())

    certificats_b = client.get("/api/v1/evaluations/certificats", headers=entetes_manager_b())
    assert certificats_b.status_code == 200
    assert any(item["employee_id"] == collaborateur.employee_id for item in certificats_b.json())


def test_sans_consentement_l_encadrant_ne_voit_pas_le_certificat(session) -> None:
    """Le retrait du consentement suspend la projection des certificats."""
    seed(session, MOT_DE_PASSE)
    manager_b = creer_compte(EMAIL_MANAGER_B, Role.MANAGER)
    collaborateur = creer_compte(EMAIL_COLLABORATEUR, Role.EMPLOYEE)
    assert collaborateur is not None

    affecter(collaborateur, manager_b)
    entetes_collaborateur = connexion(EMAIL_COLLABORATEUR, MOT_DE_PASSE_INSCRIPTION)
    demande = demander_un_parcours(entetes_collaborateur)
    creer_un_certificat(session, collaborateur.employee_id, demande["id"])

    certificats = client.get("/api/v1/evaluations/certificats", headers=entetes_manager_b())
    assert certificats.status_code == 200
    assert all(item["employee_id"] != collaborateur.employee_id for item in certificats.json())


def test_un_encadrant_ne_voit_pas_les_notifications_d_un_collaborateur_d_un_autre(
    session,
) -> None:
    """Les notifications sont cloisonnées comme le reste de l'encadrement."""
    seed(session, MOT_DE_PASSE)
    manager_b = creer_compte(EMAIL_MANAGER_B, Role.MANAGER)
    collaborateur = creer_compte(EMAIL_COLLABORATEUR, Role.EMPLOYEE)
    assert collaborateur is not None

    affecter(collaborateur, manager_b)
    session.add(
        Notification(
            employee_id=collaborateur.employee_id,
            type=AppNotificationType.GAP_DETECTED,
            title="Écart détecté",
            message="Un écart a été détecté sur votre poste.",
            audience=["EMPLOYEE", "MANAGER"],
        )
    )
    session.commit()

    liste_a = client.get("/api/v1/notifications", headers=connexion(EMAIL_MANAGER_A))
    assert liste_a.status_code == 200
    assert all(item["employee_id"] != collaborateur.employee_id for item in liste_a.json())

    liste_b = client.get("/api/v1/notifications", headers=entetes_manager_b())
    assert liste_b.status_code == 200
    assert any(item["employee_id"] == collaborateur.employee_id for item in liste_b.json())


def test_un_encadrant_ne_peut_pas_marquer_lue_la_notification_d_un_autre(session) -> None:
    """Marquer comme lue est aussi une opération cloisonnée."""
    seed(session, MOT_DE_PASSE)
    manager_b = creer_compte(EMAIL_MANAGER_B, Role.MANAGER)
    collaborateur = creer_compte(EMAIL_COLLABORATEUR, Role.EMPLOYEE)
    assert collaborateur is not None

    affecter(collaborateur, manager_b)
    notification = Notification(
        employee_id=collaborateur.employee_id,
        type=AppNotificationType.GAP_DETECTED,
        title="Écart détecté",
        message="Un écart a été détecté sur votre poste.",
        audience=["EMPLOYEE", "MANAGER"],
    )
    session.add(notification)
    session.commit()

    reponse = client.post(
        f"/api/v1/notifications/{notification.id}/lue", headers=connexion(EMAIL_MANAGER_A)
    )

    assert reponse.status_code == 404
    session.expire_all()
    assert session.get(Notification, notification.id).read_at is None


def test_une_notification_globale_reste_visible_par_tous_les_encadrants(session) -> None:
    """Une notification sans collaborateur ne relève d'aucune équipe."""
    seed(session, MOT_DE_PASSE)
    session.add(
        Notification(
            employee_id=None,
            type=AppNotificationType.GAP_DETECTED,
            title="Information générale",
            message="Une information de plateforme.",
            audience=["MANAGER", "RH"],
        )
    )
    session.commit()

    reponse = client.get("/api/v1/notifications", headers=connexion(EMAIL_MANAGER_A))
    assert reponse.status_code == 200
    assert any(item["employee_id"] is None for item in reponse.json())


# --- Le collaborateur sans encadrant ----------------------------------------


def test_un_collaborateur_sans_encadrant_est_invisible_de_toute_equipe(session) -> None:
    """Sans encadrant affecté, un collaborateur n'appartient à aucune équipe."""
    seed(session, MOT_DE_PASSE)
    collaborateur = creer_compte(EMAIL_SANS_ENCADRANT, Role.EMPLOYEE)
    assert collaborateur is not None
    assert collaborateur.manager_id is None

    entetes_collaborateur = connexion(EMAIL_SANS_ENCADRANT, MOT_DE_PASSE_INSCRIPTION)
    demande = demander_un_parcours(entetes_collaborateur)

    for chemin in ("/api/v1/formations/validations", "/api/v1/formations/equipe"):
        reponse = client.get(chemin, headers=connexion(EMAIL_MANAGER_A))
        assert reponse.status_code == 200
        assert all(item["id"] != demande["id"] for item in reponse.json())

    decision = client.post(
        f"/api/v1/formations/demandes/{demande['id']}/decision",
        json={"decision": "APPROVE", "note": "Parcours validé."},
        headers=connexion(EMAIL_MANAGER_A),
    )
    assert decision.status_code == 403


def test_retirer_l_encadrant_rend_le_collaborateur_invisible(session) -> None:
    """Retirer l'affectation referme l'espace d'encadrement du collaborateur."""
    seed(session, MOT_DE_PASSE)
    manager = session.scalar(select(User).where(User.email == EMAIL_MANAGER_A))
    collaborateur = session.scalar(select(User).where(User.employee_id == EMPLOYEE_ID))
    assert manager is not None
    assert collaborateur is not None

    entetes_collaborateur = connexion(EMAIL_EMPLOYE)
    demande = demander_un_parcours(entetes_collaborateur)

    affecter(collaborateur, None)
    session.expire_all()
    assert session.get(User, collaborateur.id).manager_id is None

    file = client.get("/api/v1/formations/validations", headers=connexion(EMAIL_MANAGER_A))
    assert file.status_code == 200
    assert all(item["id"] != demande["id"] for item in file.json())

    decision = client.post(
        f"/api/v1/formations/demandes/{demande['id']}/decision",
        json={"decision": "APPROVE", "note": "Parcours validé."},
        headers=connexion(EMAIL_MANAGER_A),
    )
    assert decision.status_code == 403


def test_l_administrateur_peut_affecter_puis_l_encadrant_decide(session) -> None:
    """Le parcours complet d'affectation fonctionne de bout en bout."""
    seed(session, MOT_DE_PASSE)
    manager = session.scalar(select(User).where(User.email == EMAIL_MANAGER_A))
    collaborateur = creer_compte(EMAIL_COLLABORATEUR, Role.EMPLOYEE)
    assert manager is not None
    assert collaborateur is not None

    entetes_collaborateur = connexion(EMAIL_COLLABORATEUR, MOT_DE_PASSE_INSCRIPTION)
    demande = demander_un_parcours(entetes_collaborateur)

    avant = client.post(
        f"/api/v1/formations/demandes/{demande['id']}/decision",
        json={"decision": "APPROVE", "note": "Parcours validé."},
        headers=connexion(EMAIL_MANAGER_A),
    )
    assert avant.status_code == 403

    affecter(collaborateur, manager)

    apres = client.post(
        f"/api/v1/formations/demandes/{demande['id']}/decision",
        json={"decision": "APPROVE", "note": "Parcours validé."},
        headers=connexion(EMAIL_MANAGER_A),
    )
    assert apres.status_code == 200
    assert apres.json()["status"] == "APPROVED"


def test_l_affectation_est_journalisee(session) -> None:
    """L'affectation d'un encadrant est une décision sensible : elle est tracée."""
    seed(session, MOT_DE_PASSE)
    manager = session.scalar(select(User).where(User.email == EMAIL_MANAGER_A))
    collaborateur = session.scalar(select(User).where(User.employee_id == EMPLOYEE_ID))
    assert manager is not None
    assert collaborateur is not None

    affecter(collaborateur, manager)

    journal = client.get("/api/v1/audit?maximum=100", headers=entetes_admin())
    assert journal.status_code == 200
    actions = [entree["action"] for entree in journal.json()]
    assert "Affectation d'un encadrant" in actions


def test_la_demande_reste_intacte_apres_un_refus_de_decision(session) -> None:
    """Un refus hors équipe ne modifie pas la demande : elle reste en attente."""
    seed(session, MOT_DE_PASSE)
    manager_b = creer_compte(EMAIL_MANAGER_B, Role.MANAGER)
    collaborateur = creer_compte(EMAIL_COLLABORATEUR, Role.EMPLOYEE)
    assert manager_b is not None
    assert collaborateur is not None

    affecter(collaborateur, manager_b)
    entetes_collaborateur = connexion(EMAIL_COLLABORATEUR, MOT_DE_PASSE_INSCRIPTION)
    demande = demander_un_parcours(entetes_collaborateur)

    refus = client.post(
        f"/api/v1/formations/demandes/{demande['id']}/decision",
        json={"decision": "APPROVE", "note": "Parcours validé."},
        headers=connexion(EMAIL_MANAGER_A),
    )
    assert refus.status_code == 403

    session.expire_all()
    demande_en_base = session.scalar(
        select(TrainingRequest).where(TrainingRequest.id == uuid.UUID(demande["id"]))
    )
    assert demande_en_base is not None
    assert demande_en_base.status.value == "PENDING"
    assert demande_en_base.supervisor_id is None
