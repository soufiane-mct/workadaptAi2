"""Session par cookie `httpOnly`.

En mode `cookie`, la session ne vit pas dans le navigateur : le serveur pose
un cookie que le JavaScript de la page ne peut pas lire. Ces tests vérifient
que le jeton ne fuit **pas** dans le corps de la réponse, et que la session
fonctionne quand même.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.config import settings
from app.core.session_cookies import COOKIE_ACCES, COOKIE_REFRESH
from app.db.seed import seed
from app.main import app
from app.models import RefreshToken, User
from app.models.enums import Role

client = TestClient(app)

MOT_DE_PASSE = "MotDePasse2026!"


@pytest.fixture
def mode_cookie(monkeypatch: pytest.MonkeyPatch) -> None:
    """Bascule le serveur en mode session par cookie."""
    monkeypatch.setattr(settings, "auth_mode", "cookie")


def inscription(role: str = "EMPLOYEE") -> dict[str, object]:
    return {
        "email": "lea.moreau@workadapt.demo",
        "password": MOT_DE_PASSE,
        "first_name": "Léa",
        "last_name": "Moreau",
        "role": role,
        "department": "Ingénierie",
        "job_title": "Développeuse",
    }


def test_connexion_pose_un_cookie_httponly_et_ne_renvoie_aucun_jeton(
    session, mode_cookie: None
) -> None:
    reponse = client.post("/api/v1/auth/register", json=inscription())

    assert reponse.status_code == 201, reponse.text
    corps = reponse.json()
    assert corps["mode"] == "cookie"
    assert corps["access_token"] == ""
    assert corps["refresh_token"] == ""

    cookie_acces = reponse.headers.get("set-cookie", "")
    assert COOKIE_ACCES in cookie_acces
    assert "HttpOnly" in cookie_acces
    assert "SameSite=strict" in cookie_acces.replace("samesite=strict", "SameSite=strict")


def test_le_cookie_httponly_n_est_pas_lisible_par_javascript(session, mode_cookie: None) -> None:
    reponse = client.post("/api/v1/auth/register", json=inscription())

    entetes = reponse.headers.get_list("set-cookie")
    assert all("httponly" in entete.lower() for entete in entetes)


def test_une_requete_authentifiee_avec_le_seul_cookie_est_acceptee(
    session, mode_cookie: None
) -> None:
    client.post("/api/v1/auth/register", json=inscription())
    cookies = client.cookies

    reponse = client.get("/api/v1/auth/me")

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["email"] == "lea.moreau@workadapt.demo"
    assert cookies.get(COOKIE_ACCES)


def test_une_requete_sans_cookie_est_refusee(session, mode_cookie: None) -> None:
    client.post("/api/v1/auth/register", json=inscription())
    client.cookies.clear()

    reponse = client.get("/api/v1/auth/me")

    assert reponse.status_code == 401


def test_le_rafraichissement_passe_par_le_cookie(session, mode_cookie: None) -> None:
    client.post("/api/v1/auth/register", json=inscription())
    ancien = client.cookies.get(COOKIE_REFRESH)

    reponse = client.post("/api/v1/auth/refresh", json={})

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["mode"] == "cookie"
    assert client.cookies.get(COOKIE_REFRESH) != ancien

    # L'ancien jeton est révoqué : il ne peut plus servir.
    stocke = session.scalar(select(RefreshToken).where(RefreshToken.revoked_at.is_not(None)))
    assert stocke is not None


def test_la_deconnexion_revoque_la_session_et_efface_les_cookies(
    session, mode_cookie: None
) -> None:
    client.post("/api/v1/auth/register", json=inscription())

    reponse = client.post("/api/v1/auth/logout", json={})

    assert reponse.status_code == 204, reponse.text
    assert not client.cookies.get(COOKIE_ACCES)
    assert not client.cookies.get(COOKIE_REFRESH)

    # La session est bien fermée côté serveur.
    compte = session.scalar(select(User).where(User.email == "lea.moreau@workadapt.demo"))
    assert compte is not None
    jetons = session.scalars(select(RefreshToken)).all()
    assert all(jeton.revoked_at is not None for jeton in jetons)


def test_le_rafraichissement_sans_cookie_est_refuse(session, mode_cookie: None) -> None:
    client.post("/api/v1/auth/register", json=inscription())
    client.cookies.clear()

    reponse = client.post("/api/v1/auth/refresh", json={})

    assert reponse.status_code == 401


def test_le_mode_jeton_ne_change_ni_les_reponses_ni_les_cookies(session) -> None:
    """Le mode de développement continue de renvoyer les jetons."""
    reponse = client.post("/api/v1/auth/register", json=inscription())

    assert reponse.status_code == 201, reponse.text
    corps = reponse.json()
    assert corps["mode"] == "bearer"
    assert corps["access_token"]
    assert corps["refresh_token"]
    assert not reponse.headers.get("set-cookie")


def test_le_scope_de_l_organisation_est_lu_dans_le_cookie(session, mode_cookie: None) -> None:
    """Le cookie porte l'organisation : le cloisonnement reste vérifié."""
    seed(session, settings.seed_password)
    reponse = client.post(
        "/api/v1/auth/login",
        json={"email": "soufiane.mechta@workadapt.demo", "password": settings.seed_password},
    )
    assert reponse.status_code == 200, reponse.text

    profil = client.get("/api/v1/profil")

    assert profil.status_code == 200, profil.text
    assert profil.json()["employee_id"] == "emp-0001"


def test_un_compte_administrateur_peut_etre_cree_en_mode_cookie(session, mode_cookie: None) -> None:
    reponse = client.post("/api/v1/auth/register", json=inscription(role="ADMIN"))

    assert reponse.status_code == 201, reponse.text
    compte = session.scalar(select(User).where(User.email == "lea.moreau@workadapt.demo"))
    assert compte is not None
    assert compte.role == Role.ADMIN
