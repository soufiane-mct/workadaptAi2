"""Approbation administrative des inscriptions : validation, refus et provisionnement.

Le serveur est l'autorité : le rôle demandé reste « en attente » jusqu'à la
décision d'un administrateur, et c'est lui qui refuse l'accès métier.
"""

import sys

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db.admin import provisionner
from app.db.seed import seed
from app.main import app
from app.models import AuditEntry, User
from app.models.enums import Role, RoleSource

client = TestClient(app)

MOT_DE_PASSE = "Demo2026!"
MOT_DE_PASSE_INSCRIPTION = "MotDePasse2026!"

ADMIN_PLATEFORME = "yassine.berrada@workadapt.demo"


def inscription(email: str = "camille.durand@workadapt.demo", role: str = "EMPLOYEE") -> dict:
    """Payload d'inscription."""
    return {
        "email": email,
        "password": MOT_DE_PASSE_INSCRIPTION,
        "first_name": "Camille",
        "last_name": "Durand",
        "role": role,
        "department": "Ingénierie",
        "job_title": "Développeuse",
    }


def creer_compte(email: str = "camille.durand@workadapt.demo", role: str = "EMPLOYEE") -> dict:
    """Inscrit un compte et renvoie ses jetons."""
    reponse = client.post("/api/v1/auth/register", json=inscription(email, role))
    assert reponse.status_code == 201, reponse.text
    return reponse.json()


def entete_jeton(access_token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {access_token}"}


def connexion_administrateur() -> dict[str, str]:
    """Session de l'administrateur racine de la plateforme."""
    reponse = client.post(
        "/api/v1/auth/login",
        json={"email": ADMIN_PLATEFORME, "password": MOT_DE_PASSE},
    )
    assert reponse.status_code == 200, reponse.text
    return entete_jeton(reponse.json()["access_token"])


# --- Compte en attente ------------------------------------------------------


def test_inscription_ouvre_une_session_mais_refuse_l_acces_metier(session) -> None:
    jetons = creer_compte()

    lecture = client.get("/api/v1/profil/competences", headers=entete_jeton(jetons["access_token"]))

    assert lecture.status_code == 403
    assert "validation" in lecture.json()["detail"].lower()


def test_le_compte_en_attente_peut_lire_son_propre_profil(session) -> None:
    jetons = creer_compte(role="RH")

    reponse = client.get("/api/v1/auth/me", headers=entete_jeton(jetons["access_token"]))

    assert reponse.status_code == 200
    corps = reponse.json()
    assert corps["role"] == "RH"
    assert corps["role_source"] == "SELF"
    assert corps["role_validated"] is False


def test_le_role_demande_est_visible_mais_inutilisable(session) -> None:
    creer_compte(role="MANAGER")

    compte = session.scalar(select(User).where(User.email == "camille.durand@workadapt.demo"))

    assert compte is not None
    assert compte.role == Role.MANAGER
    assert compte.role_validated_at is None


def test_un_compte_administrateur_en_attente_n_accede_pas_a_l_espace_admin(session) -> None:
    jetons = creer_compte("admin.en.attente@workadapt.demo", "ADMIN")

    reponse = client.get("/api/v1/admin/comptes", headers=entete_jeton(jetons["access_token"]))

    assert reponse.status_code == 403
    assert "validation" in reponse.json()["detail"].lower()


def test_la_file_des_comptes_en_attente_est_comptee_par_le_serveur(session) -> None:
    seed(session, MOT_DE_PASSE)
    creer_compte("camille.durand@workadapt.demo", "EMPLOYEE")
    creer_compte("yanis.benali@workadapt.demo", "RH")

    reponse = client.get("/api/v1/admin/comptes/en-attente", headers=connexion_administrateur())

    assert reponse.status_code == 200
    corps = reponse.json()
    assert corps["total"] == 2
    assert {compte["email"] for compte in corps["accounts"]} == {
        "camille.durand@workadapt.demo",
        "yanis.benali@workadapt.demo",
    }


# --- Validation -------------------------------------------------------------


def test_la_validation_ouvre_l_acces_metier(session) -> None:
    seed(session, MOT_DE_PASSE)
    jetons = creer_compte()
    cible = session.scalar(select(User).where(User.email == "camille.durand@workadapt.demo"))
    assert cible is not None

    reponse = client.post(
        f"/api/v1/admin/comptes/{cible.id}/valider-role",
        headers=connexion_administrateur(),
    )

    assert reponse.status_code == 200
    assert reponse.json()["role_validated"] is True
    lecture = client.get("/api/v1/profil/competences", headers=entete_jeton(jetons["access_token"]))
    assert lecture.status_code == 200


def test_la_validation_est_journalisee(session) -> None:
    seed(session, MOT_DE_PASSE)
    creer_compte()
    cible = session.scalar(select(User).where(User.email == "camille.durand@workadapt.demo"))
    assert cible is not None

    client.post(
        f"/api/v1/admin/comptes/{cible.id}/valider-role",
        headers=connexion_administrateur(),
    )

    entree = session.scalar(select(AuditEntry).where(AuditEntry.action == "Validation de rôle"))
    assert entree is not None
    assert entree.actor == ADMIN_PLATEFORME


def test_un_administrateur_ne_peut_pas_valider_son_propre_compte(session) -> None:
    seed(session, MOT_DE_PASSE)
    administrateur = session.scalar(select(User).where(User.email == ADMIN_PLATEFORME))
    assert administrateur is not None

    reponse = client.post(
        f"/api/v1/admin/comptes/{administrateur.id}/valider-role",
        headers=connexion_administrateur(),
    )

    assert reponse.status_code == 403
    assert "propre" in reponse.json()["detail"].lower()


def test_la_racine_plateforme_valide_un_compte_administrateur(session) -> None:
    seed(session, MOT_DE_PASSE)
    creer_compte("admin.valide@workadapt.demo", "ADMIN")
    cible = session.scalar(select(User).where(User.email == "admin.valide@workadapt.demo"))
    assert cible is not None

    reponse = client.post(
        f"/api/v1/admin/comptes/{cible.id}/valider-role",
        headers=connexion_administrateur(),
    )

    assert reponse.status_code == 200
    session.expire_all()
    compte = session.get(User, cible.id)
    assert compte is not None
    assert compte.role == Role.ADMIN
    assert compte.role_source == RoleSource.ADMIN


def test_un_administrateur_valide_ne_valide_pas_un_compte_administrateur(session) -> None:
    seed(session, MOT_DE_PASSE)
    creer_compte("admin.valide@workadapt.demo", "ADMIN")
    cible = session.scalar(select(User).where(User.email == "admin.valide@workadapt.demo"))
    assert cible is not None
    client.post(
        f"/api/v1/admin/comptes/{cible.id}/valider-role",
        headers=connexion_administrateur(),
    )

    # Le compte validé devient administrateur : il ne peut plus valider un
    # autre compte administrateur.
    jetons_administrateur = client.post(
        "/api/v1/auth/login",
        json={"email": "admin.valide@workadapt.demo", "password": MOT_DE_PASSE_INSCRIPTION},
    ).json()
    creer_compte("admin.second@workadapt.demo", "ADMIN")
    second = session.scalar(select(User).where(User.email == "admin.second@workadapt.demo"))
    assert second is not None

    reponse = client.post(
        f"/api/v1/admin/comptes/{second.id}/valider-role",
        headers=entete_jeton(jetons_administrateur["access_token"]),
    )

    assert reponse.status_code == 403
    assert "plateforme" in reponse.json()["detail"].lower()


def test_un_administrateur_valide_valide_un_compte_collaborateur(session) -> None:
    seed(session, MOT_DE_PASSE)
    creer_compte("admin.valide@workadapt.demo", "ADMIN")
    cible = session.scalar(select(User).where(User.email == "admin.valide@workadapt.demo"))
    assert cible is not None
    client.post(
        f"/api/v1/admin/comptes/{cible.id}/valider-role",
        headers=connexion_administrateur(),
    )
    jetons_administrateur = client.post(
        "/api/v1/auth/login",
        json={"email": "admin.valide@workadapt.demo", "password": MOT_DE_PASSE_INSCRIPTION},
    ).json()

    creer_compte("camille.durand@workadapt.demo", "EMPLOYEE")
    collaborateur = session.scalar(
        select(User).where(User.email == "camille.durand@workadapt.demo")
    )
    assert collaborateur is not None

    reponse = client.post(
        f"/api/v1/admin/comptes/{collaborateur.id}/valider-role",
        headers=entete_jeton(jetons_administrateur["access_token"]),
    )

    assert reponse.status_code == 200


# --- Refus ------------------------------------------------------------------


def test_le_refus_desactive_le_compte_et_conserve_le_motif(session) -> None:
    seed(session, MOT_DE_PASSE)
    creer_compte()
    cible = session.scalar(select(User).where(User.email == "camille.durand@workadapt.demo"))
    assert cible is not None

    reponse = client.post(
        f"/api/v1/admin/comptes/{cible.id}/refuser-role",
        json={"reason": "Le service demandé n'existe pas dans cette équipe."},
        headers=connexion_administrateur(),
    )

    assert reponse.status_code == 200
    session.expire_all()
    compte = session.get(User, cible.id)
    assert compte is not None
    assert compte.is_active is False
    assert compte.role_rejection_reason == "Le service demandé n'existe pas dans cette équipe."


def test_le_refus_est_journalise(session) -> None:
    seed(session, MOT_DE_PASSE)
    creer_compte()
    cible = session.scalar(select(User).where(User.email == "camille.durand@workadapt.demo"))
    assert cible is not None

    client.post(
        f"/api/v1/admin/comptes/{cible.id}/refuser-role",
        json={"reason": "Le service demandé n'existe pas dans cette équipe."},
        headers=connexion_administrateur(),
    )

    entree = session.scalar(select(AuditEntry).where(AuditEntry.action == "Refus de rôle"))
    assert entree is not None
    assert entree.actor == ADMIN_PLATEFORME


def test_le_motif_du_refus_est_presente_a_la_connexion(session) -> None:
    seed(session, MOT_DE_PASSE)
    creer_compte()
    cible = session.scalar(select(User).where(User.email == "camille.durand@workadapt.demo"))
    assert cible is not None
    motif = "Le service demandé n'existe pas dans cette équipe."
    client.post(
        f"/api/v1/admin/comptes/{cible.id}/refuser-role",
        json={"reason": motif},
        headers=connexion_administrateur(),
    )

    reponse = client.post(
        "/api/v1/auth/login",
        json={"email": "camille.durand@workadapt.demo", "password": MOT_DE_PASSE_INSCRIPTION},
    )

    assert reponse.status_code == 403
    assert reponse.json()["detail"] == motif


def test_le_refus_met_fin_a_la_session_ouverte(session) -> None:
    seed(session, MOT_DE_PASSE)
    jetons = creer_compte()
    cible = session.scalar(select(User).where(User.email == "camille.durand@workadapt.demo"))
    assert cible is not None

    client.post(
        f"/api/v1/admin/comptes/{cible.id}/refuser-role",
        json={"reason": "Le service demandé n'existe pas dans cette équipe."},
        headers=connexion_administrateur(),
    )

    reponse = client.get("/api/v1/auth/me", headers=entete_jeton(jetons["access_token"]))
    assert reponse.status_code == 401


def test_le_refus_exige_un_motif_exploitable(session) -> None:
    seed(session, MOT_DE_PASSE)
    creer_compte()
    cible = session.scalar(select(User).where(User.email == "camille.durand@workadapt.demo"))
    assert cible is not None

    reponse = client.post(
        f"/api/v1/admin/comptes/{cible.id}/refuser-role",
        json={"reason": "non"},
        headers=connexion_administrateur(),
    )

    assert reponse.status_code == 422


def test_le_refus_requiert_le_droit_administratif(session) -> None:
    seed(session, MOT_DE_PASSE)
    jetons = creer_compte("camille.durand@workadapt.demo", "RH")
    cible = session.scalar(select(User).where(User.email == "camille.durand@workadapt.demo"))
    assert cible is not None

    reponse = client.post(
        f"/api/v1/admin/comptes/{cible.id}/refuser-role",
        json={"reason": "Le service demandé n'existe pas dans cette équipe."},
        headers=entete_jeton(jetons["access_token"]),
    )

    assert reponse.status_code == 403


# --- Statut de décision exposé par l'API ------------------------------------


def test_le_compte_refuse_est_expose_comme_refuse_avec_son_motif(session) -> None:
    """Un compte refusé ne doit jamais ressembler à un compte en attente."""
    seed(session, MOT_DE_PASSE)
    creer_compte()
    cible = session.scalar(select(User).where(User.email == "camille.durand@workadapt.demo"))
    assert cible is not None
    motif = "Le service demandé n'existe pas dans cette équipe."
    client.post(
        f"/api/v1/admin/comptes/{cible.id}/refuser-role",
        json={"reason": motif},
        headers=connexion_administrateur(),
    )

    reponse = client.get("/api/v1/admin/comptes", headers=connexion_administrateur())

    assert reponse.status_code == 200
    compte = next(
        item for item in reponse.json() if item["email"] == "camille.durand@workadapt.demo"
    )
    assert compte["is_active"] is False
    assert compte["role_rejection_reason"] == motif
    assert compte["role_validated"] is False


def test_le_compte_valide_est_expose_comme_actif_sans_motif(session) -> None:
    seed(session, MOT_DE_PASSE)
    creer_compte()
    cible = session.scalar(select(User).where(User.email == "camille.durand@workadapt.demo"))
    assert cible is not None
    client.post(
        f"/api/v1/admin/comptes/{cible.id}/valider-role",
        headers=connexion_administrateur(),
    )

    reponse = client.get("/api/v1/admin/comptes", headers=connexion_administrateur())

    assert reponse.status_code == 200
    compte = next(
        item for item in reponse.json() if item["email"] == "camille.durand@workadapt.demo"
    )
    assert compte["is_active"] is True
    assert compte["role_rejection_reason"] is None
    assert compte["role_validated"] is True


def test_valider_un_compte_refuse_repond_une_erreur_explicite(session) -> None:
    """Le message doit dire « refusé », pas « compte introuvable »."""
    seed(session, MOT_DE_PASSE)
    creer_compte()
    cible = session.scalar(select(User).where(User.email == "camille.durand@workadapt.demo"))
    assert cible is not None
    client.post(
        f"/api/v1/admin/comptes/{cible.id}/refuser-role",
        json={"reason": "Le service demandé n'existe pas dans cette équipe."},
        headers=connexion_administrateur(),
    )

    reponse = client.post(
        f"/api/v1/admin/comptes/{cible.id}/valider-role",
        headers=connexion_administrateur(),
    )

    assert reponse.status_code == 409
    detail = reponse.json()["detail"].lower()
    assert "refusé" in detail
    assert "introuvable" not in detail


def test_refuser_un_compte_deja_refuse_respond_une_erreur_explicite(session) -> None:
    seed(session, MOT_DE_PASSE)
    creer_compte()
    cible = session.scalar(select(User).where(User.email == "camille.durand@workadapt.demo"))
    assert cible is not None
    client.post(
        f"/api/v1/admin/comptes/{cible.id}/refuser-role",
        json={"reason": "Le service demandé n'existe pas dans cette équipe."},
        headers=connexion_administrateur(),
    )

    reponse = client.post(
        f"/api/v1/admin/comptes/{cible.id}/refuser-role",
        json={"reason": "Un second motif, lui aussi explicite."},
        headers=connexion_administrateur(),
    )

    assert reponse.status_code == 409
    assert "déjà été refusé" in reponse.json()["detail"].lower()


def test_l_erreur_de_decision_privilegie_l_autorisation(session) -> None:
    """Un compte ne peut jamais décider de son propre rôle : 403, pas 409."""
    seed(session, MOT_DE_PASSE)
    administrateur = session.scalar(select(User).where(User.email == ADMIN_PLATEFORME))
    assert administrateur is not None

    reponse = client.post(
        f"/api/v1/admin/comptes/{administrateur.id}/valider-role",
        headers=connexion_administrateur(),
    )

    assert reponse.status_code == 403
    assert "propre" in reponse.json()["detail"].lower()


def test_le_compte_refuse_ne_rejoint_pas_la_file_des_comptes_en_attente(session) -> None:
    seed(session, MOT_DE_PASSE)
    creer_compte()
    cible = session.scalar(select(User).where(User.email == "camille.durand@workadapt.demo"))
    assert cible is not None
    client.post(
        f"/api/v1/admin/comptes/{cible.id}/refuser-role",
        json={"reason": "Le service demandé n'existe pas dans cette équipe."},
        headers=connexion_administrateur(),
    )

    reponse = client.get("/api/v1/admin/comptes/en-attente", headers=connexion_administrateur())

    assert reponse.status_code == 200
    assert reponse.json()["total"] == 0
    assert reponse.json()["accounts"] == []


# --- Provisionnement du premier administrateur ------------------------------


def test_le_premier_administrateur_est_provisionne(session) -> None:
    compte, message = provisionner(
        session,
        email="admin.racine@workadapt.demo",
        password=MOT_DE_PASSE_INSCRIPTION,
        full_name="Racine Admin",
        department=None,
        job_title=None,
        force=False,
    )

    assert compte is not None
    assert compte.role == Role.ADMIN
    assert compte.role_source == RoleSource.DEMO
    assert compte.role_validated_at is not None
    assert "provisionné" in message.lower()
    entree = session.scalar(
        select(AuditEntry).where(AuditEntry.action == "Provisionnement administrateur")
    )
    assert entree is not None


def test_le_provisionnement_refuse_un_second_administrateur(session) -> None:
    seed(session, MOT_DE_PASSE)

    compte, message = provisionner(
        session,
        email="admin.second@workadapt.demo",
        password=MOT_DE_PASSE_INSCRIPTION,
        full_name="Second Admin",
        department=None,
        job_title=None,
        force=False,
    )

    assert compte is None
    assert "administrateur existe déjà" in message.lower()


def test_le_provisionnement_avec_force_reinitialise_le_compte(session) -> None:
    seed(session, MOT_DE_PASSE)

    compte, message = provisionner(
        session,
        email=ADMIN_PLATEFORME,
        password=MOT_DE_PASSE_INSCRIPTION,
        full_name="Racine Admin",
        department=None,
        job_title=None,
        force=True,
    )

    assert compte is not None
    assert "réinitialisé" in message.lower()
    assert compte.role == Role.ADMIN
    assert compte.role_source == RoleSource.DEMO


def test_le_provisionnement_refuse_un_mot_de_passe_faible(session) -> None:
    compte, message = provisionner(
        session,
        email="admin.racine@workadapt.demo",
        password="court",
        full_name="Racine Admin",
        department=None,
        job_title=None,
        force=False,
    )

    assert compte is None
    assert "10 caractères" in message


def test_la_commande_de_provisionnement_signale_le_refus(monkeypatch, capsys, session) -> None:
    seed(session, MOT_DE_PASSE)
    monkeypatch.setattr(
        sys,
        "argv",
        ["admin", "--email", "admin.second@workadapt.demo", "--password", MOT_DE_PASSE_INSCRIPTION],
    )

    from app.db.admin import main

    code = main()

    assert code == 1
    assert "refusé" in capsys.readouterr().out
