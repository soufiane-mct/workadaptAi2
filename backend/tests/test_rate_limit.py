"""Limitation de débit : par adresse IP et par utilisateur.

Ces tests vérifient le **comportement observable** : une requête servie
puis refusée, avec un en-tête qui indique quand réessayer. Un limiteur
qui ne refuse rien ne protège rien.
"""

from __future__ import annotations

from datetime import UTC, datetime

from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.core.config import settings
from app.core.db import SessionLocal
from app.core.security import create_access_token
from app.core.tenant import ORGANISATION_DEFAUT
from app.main import app
from app.models import RateLimitCounter, User
from app.models.enums import Role, RoleSource
from app.services import rate_limit

client = TestClient(app)


def _compte(email: str = "camille.durand@workadapt.demo") -> User:
    """Compte minimal, créé dans l'organisation de test."""
    with SessionLocal() as session:
        compte = User(
            email=email,
            password_hash="x",
            role=Role.EMPLOYEE,
            role_source=RoleSource.ADMIN,
            employee_id="emp-0001",
            full_name="Camille Durand",
            organization_id=ORGANISATION_DEFAUT,
        )
        session.add(compte)
        session.commit()
        return compte


def _jeton(compte: User) -> str:
    return create_access_token(
        compte.id,
        compte.role.value,
        compte.employee_id,
        compte.organization_id,
    )


#: Instant fixe utilise par les tests qui comptent. Les fenetres de
#: limitation sont alignees sur l'horloge : sans cet instant fige, un test
#: qui dure une fraction de seconde peut chevaucher une frontiere de minute
#: et voir son compteur repartir dans une fenetre neuve. Le comportement
#: observe serait alors correct, mais imprevisible : c'est-a-dire flaky.
INSTANT_FIGE = datetime(2026, 12, 12, 10, 0, 5, tzinfo=UTC)


# --------------------------------------------------------------------------
# Le limiteur, pris isolement
# --------------------------------------------------------------------------


def test_un_compteur_s_incremente_a_chaque_appel(session) -> None:
    premier = rate_limit.autorise(
        session, scope="ip", cle="une-cle", plafond=10, fenetre_s=60, instant=INSTANT_FIGE
    )
    second = rate_limit.autorise(
        session, scope="ip", cle="une-cle", plafond=10, fenetre_s=60, instant=INSTANT_FIGE
    )

    assert premier.autorise is True
    assert second.autorise is True
    assert premier.compte == 1
    assert second.compte == 2


def test_le_plafond_est_refuse_au_dela(session) -> None:
    for _ in range(3):
        rate_limit.autorise(
            session, scope="ip", cle="une-cle", plafond=3, fenetre_s=60, instant=INSTANT_FIGE
        )

    refuse = rate_limit.autorise(
        session, scope="ip", cle="une-cle", plafond=3, fenetre_s=60, instant=INSTANT_FIGE
    )

    assert refuse.autorise is False
    assert refuse.compte == 4
    assert refuse.raison == "RATE_LIMIT_IP"
    assert refuse.retry_after_s >= 1


def test_une_cle_differente_a_son_propre_compteur(session) -> None:
    rate_limit.autorise(
        session, scope="ip", cle="une-cle", plafond=1, fenetre_s=60, instant=INSTANT_FIGE
    )

    autre = rate_limit.autorise(
        session, scope="ip", cle="une-autre-cle", plafond=1, fenetre_s=60, instant=INSTANT_FIGE
    )

    assert autre.autorise is True
    assert autre.compte == 1


def test_la_fenetre_se_ouvre_a_l_alignment(session) -> None:
    """Deux appels à plus d'une minute d'écart tombent dans deux fenêtres."""
    depart = datetime(2026, 12, 12, 10, 0, 5, tzinfo=UTC)

    premier = rate_limit.autorise(
        session,
        scope="ip",
        cle="une-cle",
        plafond=1,
        fenetre_s=60,
        instant=depart,
    )
    second = rate_limit.autorise(
        session,
        scope="ip",
        cle="une-cle",
        plafond=1,
        fenetre_s=60,
        instant=depart.replace(minute=1),
    )

    assert premier.autorise is True
    assert second.autorise is True
    assert second.compte == 1


def test_deux_appels_de_la_meme_minute_partagent_le_compteur(session) -> None:
    """Deux appels quarante secondes apart restent dans la même fenêtre."""
    depart = datetime(2026, 12, 12, 10, 0, 5, tzinfo=UTC)

    premier = rate_limit.autorise(
        session,
        scope="ip",
        cle="une-cle",
        plafond=1,
        fenetre_s=60,
        instant=depart,
    )
    second = rate_limit.autorise(
        session,
        scope="ip",
        cle="une-cle",
        plafond=1,
        fenetre_s=60,
        instant=depart.replace(second=45),
    )

    assert premier.autorise is True
    assert second.autorise is False
    assert second.compte == 2


def test_le_compteur_est_durable_et_global(session) -> None:
    """Le compteur survit à la session : il est en base, pas en mémoire."""
    rate_limit.autorise(session, scope="ip", cle="une-cle", plafond=10, fenetre_s=60)
    session.commit()

    with SessionLocal() as autre_session:
        total = autre_session.scalar(
            select(func.count(RateLimitCounter.id)).where(RateLimitCounter.scope == "ip")
        )

    assert total == 1


def test_la_purge_retire_les_compteurs_hors_retention(session) -> None:
    rate_limit.autorise(session, scope="ip", cle="une-cle", plafond=10, fenetre_s=60)
    session.commit()

    supprimes = rate_limit.purger(session, avant=datetime.now(UTC))

    assert supprimes >= 1
    restant = session.scalar(select(func.count(RateLimitCounter.id)))
    assert restant == 0


def test_l_adresse_ip_est_pseudonymisee_et_non_conservee_en_clair(session) -> None:
    rate_limit.autorise(
        session,
        scope="ip",
        cle=rate_limit.pseudonyme_adresse("203.0.113.7"),
        plafond=10,
        fenetre_s=60,
    )
    session.commit()

    with SessionLocal() as autre_session:
        lignes = autre_session.scalars(select(RateLimitCounter)).all()

    assert lignes
    for ligne in lignes:
        assert "203.0.113.7" not in ligne.key_hash
        assert len(ligne.key_hash) == 64


def test_la_pseudonymisation_est_stable_et_specifique() -> None:
    premiere = rate_limit.pseudonyme_adresse("203.0.113.7")
    seconde = rate_limit.pseudonyme_adresse("203.0.113.7")
    autre = rate_limit.pseudonyme_adresse("203.0.113.8")

    assert premiere == seconde
    assert premiere != autre


# --------------------------------------------------------------------------
# L'API, servie
# --------------------------------------------------------------------------


def test_l_api_refuse_au_dela_du_plafond_par_adresse_ip(monkeypatch) -> None:
    monkeypatch.setattr(settings, "rate_limit_ip_per_minute", 3)

    for _ in range(3):
        reponse = client.get("/api/v1/ping")
        assert reponse.status_code == 200, reponse.text

    refuse = client.get("/api/v1/ping")

    assert refuse.status_code == 429
    assert "Retry-After" in refuse.headers
    assert "Trop de requêtes" in refuse.json()["detail"]


def test_le_plafond_par_utilisateur_s_applique_a_la_session(monkeypatch) -> None:
    monkeypatch.setattr(settings, "rate_limit_user_per_minute", 2)
    compte = _compte()
    entetes = {"Authorization": f"Bearer {_jeton(compte)}"}

    for _ in range(2):
        reponse = client.get("/api/v1/auth/me", headers=entetes)
        assert reponse.status_code == 200, reponse.text

    refuse = client.get("/api/v1/auth/me", headers=entetes)

    assert refuse.status_code == 429
    assert refuse.headers["X-RateLimit-Scope"] == "user"


def test_la_connexion_est_limitee_plus_strictement(monkeypatch) -> None:
    monkeypatch.setattr(settings, "rate_limit_ip_auth_per_minute", 2)
    monkeypatch.setattr(settings, "rate_limit_ip_per_minute", 100)

    for _ in range(2):
        client.post(
            "/api/v1/auth/login",
            json={"email": "personne@workadapt.demo", "password": "MotDePasse2026!"},
        )

    refuse = client.post(
        "/api/v1/auth/login",
        json={"email": "personne@workadapt.demo", "password": "MotDePasse2026!"},
    )

    assert refuse.status_code == 429
    assert refuse.headers["X-RateLimit-Scope"] == "ip_auth"


def test_le_plafond_strict_ne_concerne_que_les_verifications_de_secret(
    monkeypatch,
) -> None:
    """Le plafond strict protège le mot de passe, pas toute la route.

    L'inscription, le renouvellement de session et la déconnexion ne
    vérifient aucun secret : les borner à la limite des essais de mot de
    passe bloquerait des usages légitimes — et une recette d'intégration
    en fait plusieurs en une minute.
    """
    monkeypatch.setattr(settings, "rate_limit_ip_auth_per_minute", 1)
    monkeypatch.setattr(settings, "rate_limit_ip_per_minute", 100)

    for _ in range(3):
        reponse = client.post(
            "/api/v1/auth/register",
            json={
                "email": "inscription@workadapt.demo",
                "password": "MotDePasse2026!",
                "first_name": "Camille",
                "last_name": "Durand",
                "role": "EMPLOYEE",
            },
        )
        assert reponse.status_code in (201, 409), reponse.text


def test_la_sante_du_service_reste_atteignable(monkeypatch) -> None:
    """Une supervision doit toujours pouvoir joindre le service."""
    monkeypatch.setattr(settings, "rate_limit_ip_per_minute", 1)

    client.get("/api/v1/ping")
    client.get("/api/v1/ping")

    assert client.get("/health").status_code == 200
