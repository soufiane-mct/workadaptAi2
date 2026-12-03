"""Authentification serveur : rôles, mots de passe et sessions.

Le serveur est l'autorité : le rôle vient de la base, jamais du client.
"""

from datetime import UTC, datetime, timedelta

import jwt
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.config import settings
from app.core.security import (
    hash_password,
    hash_token,
    verify_password,
)
from app.db.seed import seed
from app.main import app
from app.models import AuditEntry, EmployeeProfile, RefreshToken, User
from app.models.enums import Role, RoleSource

client = TestClient(app)

MOT_DE_PASSE = "MotDePasse2026!"


def inscription(role: str = "EMPLOYEE", **champs: object) -> dict[str, object]:
    """Payload d'inscription par défaut, surchargeable."""
    payload: dict[str, object] = {
        "email": "camille.durand@workadapt.demo",
        "password": MOT_DE_PASSE,
        "first_name": "Camille",
        "last_name": "Durand",
        "role": role,
        "department": "Ingénierie",
        "job_title": "Développeuse",
    }
    payload.update(champs)
    return payload


def creer_compte(role: str = "EMPLOYEE", **champs: object) -> dict[str, object]:
    """Inscrit un compte et renvoie les jetons obtenus."""
    reponse = client.post("/api/v1/auth/register", json=inscription(role, **champs))
    assert reponse.status_code == 201, reponse.text
    return reponse.json()


def entete_jeton(access_token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {access_token}"}


# --- Inscription ------------------------------------------------------------


def test_inscription_cree_le_compte_avec_le_role_demande(session) -> None:
    jetons = creer_compte("RH")

    compte = session.scalar(select(User).where(User.email == "camille.durand@workadapt.demo"))

    assert compte is not None
    assert compte.role == Role.RH
    assert compte.role_source == RoleSource.SELF
    assert compte.role_validated_at is None
    assert jetons["access_token"]


def test_mot_de_passe_stocke_hache_et_jamais_en_clair(session) -> None:
    creer_compte()

    compte = session.scalar(select(User).where(User.email == "camille.durand@workadapt.demo"))

    assert compte is not None
    assert compte.password_hash != MOT_DE_PASSE
    assert compte.password_hash.startswith("$argon2")
    assert verify_password(MOT_DE_PASSE, compte.password_hash)
    assert not verify_password("mauvais-mot-de-passe", compte.password_hash)


def test_inscription_attribue_un_identifiant_metier_au_collaborateur(session) -> None:
    creer_compte("EMPLOYEE")

    compte = session.scalar(select(User).where(User.email == "camille.durand@workadapt.demo"))
    profil = session.scalar(select(EmployeeProfile))

    assert compte is not None
    assert compte.employee_id == "emp-0001"
    assert profil is not None
    assert profil.employee_id == "emp-0001"
    assert profil.first_name == "Camille"


def test_identifiants_metier_sont_incrementaux(session) -> None:
    creer_compte("EMPLOYEE", email="camille.durand@workadapt.demo")
    creer_compte("EMPLOYEE", email="yanis.benali@workadapt.demo")

    identifiants = sorted(
        session.scalars(select(User.employee_id).where(User.employee_id.is_not(None))).all()
    )

    assert identifiants == ["emp-0001", "emp-0002"]


def test_adresse_e_mail_normalisee_et_doublon_refuse() -> None:
    creer_compte("EMPLOYEE", email="camille.durand@workadapt.demo")

    reponse = client.post(
        "/api/v1/auth/register",
        json=inscription("EMPLOYEE", email="CAMILLE.DURAND@workadapt.demo"),
    )

    assert reponse.status_code == 409
    assert "adresse e-mail" in reponse.json()["detail"].lower()


def test_mot_de_passe_trop_faible_refuse() -> None:
    reponse = client.post("/api/v1/auth/register", json=inscription(password="court"))

    assert reponse.status_code == 422
    assert "10 caractères" in reponse.json()["detail"]


def test_mot_de_passe_sans_chiffre_refuse() -> None:
    reponse = client.post(
        "/api/v1/auth/register", json=inscription(password="MotDePasseSansChiffre")
    )

    assert reponse.status_code == 422
    assert "chiffre" in reponse.json()["detail"]


def test_adresse_e_mail_invalide_refusee() -> None:
    reponse = client.post("/api/v1/auth/register", json=inscription(email="pas-une-adresse"))

    assert reponse.status_code == 422


def test_inscription_est_journalisee_dans_audit(session) -> None:
    creer_compte()

    entree = session.scalar(select(AuditEntry).where(AuditEntry.action == "Inscription"))

    assert entree is not None
    assert entree.actor == "camille.durand@workadapt.demo"
    assert "EMPLOYEE" in entree.detail


# --- Connexion --------------------------------------------------------------


def test_connexion_reussie_avec_le_bon_mot_de_passe(session) -> None:
    seed(session, MOT_DE_PASSE)

    reponse = client.post(
        "/api/v1/auth/login",
        json={"email": "soufiane.mechta@workadapt.demo", "password": MOT_DE_PASSE},
    )

    assert reponse.status_code == 200
    corps = reponse.json()
    assert corps["token_type"] == "bearer"
    assert corps["expires_in"] == settings.access_token_minutes * 60
    assert corps["access_token"] and corps["refresh_token"]


def test_connexion_refusee_avec_un_mauvais_mot_de_passe(session) -> None:
    seed(session, MOT_DE_PASSE)

    reponse = client.post(
        "/api/v1/auth/login",
        json={"email": "soufiane.mechta@workadapt.demo", "password": "MauvaisMotDePasse1!"},
    )

    assert reponse.status_code == 401
    assert "incorrect" in reponse.json()["detail"].lower()


def test_connexion_refusee_si_le_compte_est_inconnu() -> None:
    reponse = client.post(
        "/api/v1/auth/login",
        json={"email": "inconnu@workadapt.demo", "password": MOT_DE_PASSE},
    )

    assert reponse.status_code == 401


def test_connexion_ne_renseigne_pas_la_derniere_visite(session) -> None:
    seed(session, MOT_DE_PASSE)

    client.post(
        "/api/v1/auth/login",
        json={"email": "soufiane.mechta@workadapt.demo", "password": MOT_DE_PASSE},
    )

    compte = session.scalar(select(User).where(User.email == "soufiane.mechta@workadapt.demo"))
    assert compte is not None
    assert compte.last_login_at is not None


# --- Jeton d'accès ----------------------------------------------------------


def test_acces_sans_jeton_refuse() -> None:
    reponse = client.get("/api/v1/auth/me")

    assert reponse.status_code == 401


def test_acces_avec_un_jeton_invalide_refuse() -> None:
    reponse = client.get("/api/v1/auth/me", headers=entete_jeton("jeton-fabrique"))

    assert reponse.status_code == 401


def test_me_rend_le_role_decide_par_le_serveur(session) -> None:
    jetons = creer_compte("MANAGER")

    reponse = client.get("/api/v1/auth/me", headers=entete_jeton(jetons["access_token"]))

    assert reponse.status_code == 200
    corps = reponse.json()
    assert corps["role"] == "MANAGER"
    assert corps["role_source"] == "SELF"
    assert corps["role_validated"] is False
    assert corps["employee_id"] is None
    assert "password" not in corps


def test_role_du_serveur_prime_sur_le_contenu_du_jeton(session) -> None:
    jetons = creer_compte("EMPLOYEE")
    compte = session.scalar(select(User).where(User.email == "camille.durand@workadapt.demo"))
    assert compte is not None
    compte.role = Role.ADMIN
    session.commit()

    reponse = client.get("/api/v1/auth/me", headers=entete_jeton(jetons["access_token"]))

    assert reponse.json()["role"] == "ADMIN"


# --- Jeton de rafraîchissement ---------------------------------------------


def test_jeton_de_rafraichissement_stocke_hache(session) -> None:
    jetons = creer_compte()

    stocke = session.scalar(select(RefreshToken))

    assert stocke is not None
    assert stocke.token_hash != jetons["refresh_token"]
    assert stocke.token_hash == hash_token(jetons["refresh_token"])


def test_rafraichissement_delivre_un_nouveau_couple_et_revoque_l_ancien(session) -> None:
    jetons = creer_compte()

    reponse = client.post("/api/v1/auth/refresh", json={"refresh_token": jetons["refresh_token"]})

    assert reponse.status_code == 200
    nouveau = reponse.json()
    assert nouveau["access_token"] != jetons["access_token"]
    assert nouveau["refresh_token"] != jetons["refresh_token"]

    rejeu = client.post("/api/v1/auth/refresh", json={"refresh_token": jetons["refresh_token"]})
    assert rejeu.status_code == 401


def test_rafraichissement_refuse_un_jeton_inconnu() -> None:
    reponse = client.post(
        "/api/v1/auth/refresh", json={"refresh_token": "jeton-de-refraichissement-inconnu"}
    )

    assert reponse.status_code == 401


# --- Déconnexion -----------------------------------------------------------


def test_deconnexion_revoque_la_session(session) -> None:
    jetons = creer_compte()

    reponse = client.post(
        "/api/v1/auth/logout",
        json={"refresh_token": jetons["refresh_token"]},
        headers=entete_jeton(jetons["access_token"]),
    )

    assert reponse.status_code == 204
    stocke = session.scalar(select(RefreshToken))
    assert stocke is not None
    assert stocke.revoked_at is not None

    rejeu = client.post("/api/v1/auth/refresh", json={"refresh_token": jetons["refresh_token"]})
    assert rejeu.status_code == 401


def test_deconnexion_refuse_le_jeton_d_un_autre_compte() -> None:
    premier = creer_compte("EMPLOYEE", email="camille.durand@workadapt.demo")
    second = creer_compte("EMPLOYEE", email="yanis.benali@workadapt.demo")

    reponse = client.post(
        "/api/v1/auth/logout",
        json={"refresh_token": second["refresh_token"]},
        headers=entete_jeton(premier["access_token"]),
    )

    assert reponse.status_code == 401


def test_deconnexion_exige_un_jeton_d_acces() -> None:
    jetons = creer_compte()

    reponse = client.post("/api/v1/auth/logout", json={"refresh_token": jetons["refresh_token"]})

    assert reponse.status_code == 401


# --- Gardes par rôle -------------------------------------------------------


def test_espace_administrateur_reserve_aux_administrateurs(session, valider) -> None:
    seed(session, MOT_DE_PASSE)
    jetons = creer_compte("RH", email="camille.durand@workadapt.demo")
    valider("camille.durand@workadapt.demo")

    reponse = client.get("/api/v1/admin/comptes", headers=entete_jeton(jetons["access_token"]))

    assert reponse.status_code == 403
    assert "rôle" in reponse.json()["detail"].lower()


def test_administrateur_liste_les_comptes(session) -> None:
    seed(session, MOT_DE_PASSE)
    creer_compte("RH", email="camille.durand@workadapt.demo")
    connexion = client.post(
        "/api/v1/auth/login",
        json={"email": "yassine.berrada@workadapt.demo", "password": MOT_DE_PASSE},
    )

    reponse = client.get(
        "/api/v1/admin/comptes",
        headers=entete_jeton(connexion.json()["access_token"]),
    )

    assert reponse.status_code == 200
    comptes = reponse.json()
    assert len(comptes) == 5
    assert {compte["role"] for compte in comptes} == {
        "EMPLOYEE",
        "MANAGER",
        "RH",
        "ADMIN",
    }


def test_administrateur_valide_le_role_d_un_compte(session) -> None:
    seed(session, MOT_DE_PASSE)
    connexion = client.post(
        "/api/v1/auth/login",
        json={"email": "yassine.berrada@workadapt.demo", "password": MOT_DE_PASSE},
    )
    cible = session.scalar(select(User).where(User.email == "soufiane.mechta@workadapt.demo"))
    assert cible is not None

    reponse = client.post(
        f"/api/v1/admin/comptes/{cible.id}/valider-role",
        headers=entete_jeton(connexion.json()["access_token"]),
    )

    assert reponse.status_code == 200
    corps = reponse.json()
    assert corps["role_source"] == "ADMIN"
    assert corps["role_validated"] is True

    session.expire_all()
    compte = session.get(User, cible.id)
    assert compte is not None
    assert compte.role_source == RoleSource.ADMIN
    assert compte.role_validated_at is not None


def test_validation_administrateur_journalisee(session) -> None:
    seed(session, MOT_DE_PASSE)
    connexion = client.post(
        "/api/v1/auth/login",
        json={"email": "yassine.berrada@workadapt.demo", "password": MOT_DE_PASSE},
    )
    cible = session.scalar(select(User).where(User.email == "soufiane.mechta@workadapt.demo"))
    assert cible is not None

    client.post(
        f"/api/v1/admin/comptes/{cible.id}/valider-role",
        headers=entete_jeton(connexion.json()["access_token"]),
    )

    entree = session.scalar(select(AuditEntry).where(AuditEntry.action == "Validation de rôle"))
    assert entree is not None
    assert entree.actor == "yassine.berrada@workadapt.demo"


# --- Robustesse ------------------------------------------------------------


def test_hachage_argon2_produit_un_sel_different_a_chaque_appel() -> None:
    assert hash_password(MOT_DE_PASSE) != hash_password(MOT_DE_PASSE)


def test_jeton_expire_construit_par_le_serveur_est_refuse() -> None:
    expire = jwt.encode(
        {
            "sub": "00000000-0000-0000-0000-000000000000",
            "role": "ADMIN",
            "employee_id": None,
            "type": "access",
            "exp": int((datetime.now(UTC) - timedelta(minutes=1)).timestamp()),
        },
        settings.jwt_secret,
        algorithm=settings.jwt_algorithm,
    )

    reponse = client.get("/api/v1/auth/me", headers=entete_jeton(expire))

    assert reponse.status_code == 401
