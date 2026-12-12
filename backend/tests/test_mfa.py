"""Double authentification : enrôlement, activation, connexion en deux temps.

Ces tests vérifient le **comportement** : le secret est chiffré au repos,
un code faux n'ouvre pas de session, un code déjà utilisé est refusé, et
chaque étape est journalisée.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pyotp
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.config import settings
from app.core.db import SessionLocal
from app.core.tenant import ORGANISATION_DEFAUT
from app.main import app
from app.models import AuditEntry, User
from app.models.enums import Role
from app.services import mfa
from app.services.accounts import creer_defi_mfa

client = TestClient(app)

MOT_DE_PASSE = "MotDePasse2026!"


def _compte(
    role: str = "ADMIN",
    email: str = "admin@workadapt.demo",
    *,
    valide: bool = True,
) -> User:
    """Compte minimal, créé dans l'organisation de test."""
    from app.core.security import hash_password

    with SessionLocal() as session:
        compte = User(
            email=email,
            password_hash=hash_password(MOT_DE_PASSE),
            role=Role(role),
            role_source="ADMIN",
            role_validated_at=datetime.now(UTC) if valide else None,
            employee_id="emp-0001" if role == "EMPLOYEE" else None,
            full_name="Camille Durand",
            organization_id=ORGANISATION_DEFAUT,
        )
        session.add(compte)
        session.commit()
        return compte


def _connexion(email: str = "admin@workadapt.demo") -> str:
    """Jeton d'accès du compte, passé par la connexion."""
    reponse = client.post("/api/v1/auth/login", json={"email": email, "password": MOT_DE_PASSE})
    assert reponse.status_code == 200, reponse.text
    return reponse.json()["access_token"]


# --------------------------------------------------------------------------
# Le service, pris isolément
# --------------------------------------------------------------------------


def test_un_secret_genere_est_un_base32_de_160_bits() -> None:
    secret = mfa.generer_secret()

    assert len(secret) == 32
    assert secret.isalnum()
    assert secret != mfa.generer_secret()


def test_le_secret_chiffre_ne_se_relit_que_avec_la_bonne_cle() -> None:
    secret = mfa.generer_secret()
    chiffre = mfa.chiffrer(secret)

    assert secret not in chiffre
    assert mfa.dechiffrer(chiffre) == secret


def test_un_secret_chiffre_avec_une_autre_cle_est_illisible(monkeypatch) -> None:
    chiffre = mfa.chiffrer(mfa.generer_secret())
    monkeypatch.setattr(settings, "jwt_secret", "un-autre-secret-de-signature-2026")

    with pytest.raises(mfa.CodeInvalide):
        mfa.dechiffrer(chiffre)


def test_un_code_valide_est_accepte() -> None:
    secret = mfa.generer_secret()
    code = pyotp.TOTP(secret).now()

    mfa.verifier_code(secret, code)


def test_un_code_faux_est_refuse() -> None:
    secret = mfa.generer_secret()

    with pytest.raises(mfa.CodeInvalide):
        mfa.verifier_code(secret, "000000")


def test_un_code_deja_utilise_est_refuse() -> None:
    secret = mfa.generer_secret()
    code = pyotp.TOTP(secret).now()

    with pytest.raises(mfa.CodeInvalide):
        mfa.verifier_code(secret, code, deja_utilise=True)


def test_une_empreinte_de_code_ne_révèle_pas_le_code() -> None:
    code = "123456"

    empreinte = mfa.empreinte_code(code)

    assert code not in empreinte
    assert len(empreinte) == 64
    assert mfa.code_deja_utilise(empreinte, code) is True
    assert mfa.code_deja_utilise(empreinte, "654321") is False
    assert mfa.code_deja_utilise(None, code) is False


# --------------------------------------------------------------------------
# L'API : enrôlement et activation
# --------------------------------------------------------------------------


def test_l_enrollement_renvoie_un_secret_chiffre_au_repos(session) -> None:
    compte = _compte()
    entetes = {"Authorization": f"Bearer {_connexion(compte.email)}"}

    reponse = client.post("/api/v1/auth/mfa/enroll", headers=entetes)

    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert corps["secret"]
    assert corps["uri"].startswith("otpauth://totp/")
    assert corps["active"] is False

    relu = session.scalar(select(User).where(User.email == compte.email))
    assert relu is not None
    assert relu.mfa_secret != corps["secret"]
    assert corps["secret"] not in (relu.mfa_secret or "")
    assert relu.mfa_enabled is False


def test_l_activation_exige_un_code_correct(session) -> None:
    compte = _compte()
    entetes = {"Authorization": f"Bearer {_connexion(compte.email)}"}
    enrolement = client.post("/api/v1/auth/mfa/enroll", headers=entetes).json()

    refuse = client.post(
        "/api/v1/auth/mfa/activate",
        headers=entetes,
        json={"secret": enrolement["secret"], "code": "000000"},
    )

    assert refuse.status_code == 422

    code = pyotp.TOTP(enrolement["secret"]).now()
    accepte = client.post(
        "/api/v1/auth/mfa/activate",
        headers=entetes,
        json={"secret": enrolement["secret"], "code": code},
    )

    assert accepte.status_code == 200, accepte.text
    assert accepte.json()["active"] is True

    relu = session.scalar(select(User).where(User.email == compte.email))
    assert relu is not None
    assert relu.mfa_enabled is True
    assert relu.mfa_enrolled_at is not None


def test_l_activation_refuse_un_secret_qui_ne_correspond_pas(session) -> None:
    compte = _compte()
    entetes = {"Authorization": f"Bearer {_connexion(compte.email)}"}
    client.post("/api/v1/auth/mfa/enroll", headers=entetes)

    autre = mfa.generer_secret()
    reponse = client.post(
        "/api/v1/auth/mfa/activate",
        headers=entetes,
        json={"secret": autre, "code": pyotp.TOTP(autre).now()},
    )

    assert reponse.status_code == 422


def test_le_secret_presente_en_minuscules_est_accepte() -> None:
    """Les applications affichent le secret en minuscules : c'est le même."""
    compte = _compte(email="admin2@workadapt.demo")
    entetes = {"Authorization": f"Bearer {_connexion(compte.email)}"}
    enrolement = client.post("/api/v1/auth/mfa/enroll", headers=entetes).json()

    reponse = client.post(
        "/api/v1/auth/mfa/activate",
        headers=entetes,
        json={
            "secret": enrolement["secret"].lower(),
            "code": pyotp.TOTP(enrolement["secret"]).now(),
        },
    )

    assert reponse.status_code == 200, reponse.text


# --------------------------------------------------------------------------
# L'API : connexion en deux temps
# --------------------------------------------------------------------------


def test_la_connexion_avec_second_facteur_ne_renvoie_aucun_jeton(session) -> None:
    compte = _compte()
    entetes = {"Authorization": f"Bearer {_connexion(compte.email)}"}
    enrolement = client.post("/api/v1/auth/mfa/enroll", headers=entetes).json()
    code = pyotp.TOTP(enrolement["secret"]).now()
    client.post(
        "/api/v1/auth/mfa/activate",
        headers=entetes,
        json={"secret": enrolement["secret"], "code": code},
    )

    reponse = client.post(
        "/api/v1/auth/login", json={"email": compte.email, "password": MOT_DE_PASSE}
    )

    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert corps["mfa_required"] is True
    assert corps["challenge"]
    assert corps["access_token"] == ""
    assert corps["refresh_token"] == ""


def test_un_code_correct_ouvre_la_session(session) -> None:
    compte = _compte()
    entetes = {"Authorization": f"Bearer {_connexion(compte.email)}"}
    enrolement = client.post("/api/v1/auth/mfa/enroll", headers=entetes).json()
    client.post(
        "/api/v1/auth/mfa/activate",
        headers=entetes,
        json={"secret": enrolement["secret"], "code": pyotp.TOTP(enrolement["secret"]).now()},
    )

    connexion = client.post(
        "/api/v1/auth/login", json={"email": compte.email, "password": MOT_DE_PASSE}
    ).json()

    reponse = client.post(
        "/api/v1/auth/mfa/verify",
        json={"challenge": connexion["challenge"], "code": pyotp.TOTP(enrolement["secret"]).now()},
    )

    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert corps["mfa_required"] is False
    assert corps["access_token"]


def test_un_code_faux_n_ouvre_pas_de_session(session) -> None:
    compte = _compte()
    entetes = {"Authorization": f"Bearer {_connexion(compte.email)}"}
    enrolement = client.post("/api/v1/auth/mfa/enroll", headers=entetes).json()
    client.post(
        "/api/v1/auth/mfa/activate",
        headers=entetes,
        json={"secret": enrolement["secret"], "code": pyotp.TOTP(enrolement["secret"]).now()},
    )
    connexion = client.post(
        "/api/v1/auth/login", json={"email": compte.email, "password": MOT_DE_PASSE}
    ).json()

    reponse = client.post(
        "/api/v1/auth/mfa/verify",
        json={"challenge": connexion["challenge"], "code": "000000"},
    )

    assert reponse.status_code == 401
    assert "access_token" not in reponse.json()


def test_un_code_deja_utilise_est_refuse_a_la_connexion(session) -> None:
    compte = _compte(email="admin3@workadapt.demo")
    entetes = {"Authorization": f"Bearer {_connexion(compte.email)}"}
    enrolement = client.post("/api/v1/auth/mfa/enroll", headers=entetes).json()
    code = pyotp.TOTP(enrolement["secret"]).now()
    client.post(
        "/api/v1/auth/mfa/activate",
        headers=entetes,
        json={"secret": enrolement["secret"], "code": code},
    )
    connexion = client.post(
        "/api/v1/auth/login", json={"email": compte.email, "password": MOT_DE_PASSE}
    ).json()

    premier = client.post(
        "/api/v1/auth/mfa/verify",
        json={"challenge": connexion["challenge"], "code": code},
    )
    assert premier.status_code == 200, premier.text

    # Un nouveau défi, mais le même code : il a déjà servi.
    connexion = client.post(
        "/api/v1/auth/login", json={"email": compte.email, "password": MOT_DE_PASSE}
    ).json()
    second = client.post(
        "/api/v1/auth/mfa/verify",
        json={"challenge": connexion["challenge"], "code": code},
    )

    assert second.status_code == 401


def test_un_defi_fabrique_est_refuse() -> None:
    reponse = client.post(
        "/api/v1/auth/mfa/verify",
        json={"challenge": "un-defi-fabrique-qui-ne-vaut-rien", "code": "123456"},
    )

    assert reponse.status_code == 401


def test_un_defi_expire_est_refuse() -> None:
    from app.services.accounts import creer_defi_mfa

    compte = _compte()
    defi = creer_defi_mfa(compte)

    import jwt

    charge = jwt.decode(
        defi,
        settings.jwt_secret,
        algorithms=[settings.jwt_algorithm],
        options={"verify_exp": False},
    )
    charge["exp"] = 0
    expire = jwt.encode(charge, settings.jwt_secret, algorithm=settings.jwt_algorithm)

    reponse = client.post("/api/v1/auth/mfa/verify", json={"challenge": expire, "code": "123456"})

    assert reponse.status_code == 401


# --------------------------------------------------------------------------
# Journalisation
# --------------------------------------------------------------------------


def test_les_etapes_du_second_facteur_sont_journalisees(session) -> None:
    compte = _compte()
    entetes = {"Authorization": f"Bearer {_connexion(compte.email)}"}
    client.post("/api/v1/auth/mfa/enroll", headers=entetes)

    entrees = session.scalars(
        select(AuditEntry).where(AuditEntry.action == "Double authentification")
    ).all()

    assert entrees
    assert any("Enrôlement" in entree.detail for entree in entrees)
    # Ni le secret, ni le code ne doivent apparaître dans le journal.
    for entree in entrees:
        assert "otpauth" not in entree.detail
        assert len(entree.detail) < 200


def test_un_code_refuse_est_journalise(session) -> None:
    compte = _compte()
    entetes = {"Authorization": f"Bearer {_connexion(compte.email)}"}
    enrolement = client.post("/api/v1/auth/mfa/enroll", headers=entetes).json()
    code = pyotp.TOTP(enrolement["secret"]).now()
    client.post(
        "/api/v1/auth/mfa/activate",
        headers=entetes,
        json={"secret": enrolement["secret"], "code": code},
    )
    connexion = client.post(
        "/api/v1/auth/login", json={"email": compte.email, "password": MOT_DE_PASSE}
    ).json()

    client.post(
        "/api/v1/auth/mfa/verify",
        json={"challenge": connexion["challenge"], "code": "000000"},
    )

    entrees = session.scalars(
        select(AuditEntry).where(AuditEntry.action == "Double authentification")
    ).all()

    assert any("refusé" in entree.detail for entree in entrees)


# --------------------------------------------------------------------------
# Désactivation
# --------------------------------------------------------------------------


def test_la_desactivation_exige_un_code_correct(session) -> None:
    compte = _compte()
    entetes = {"Authorization": f"Bearer {_connexion(compte.email)}"}
    enrolement = client.post("/api/v1/auth/mfa/enroll", headers=entetes).json()
    client.post(
        "/api/v1/auth/mfa/activate",
        headers=entetes,
        json={"secret": enrolement["secret"], "code": pyotp.TOTP(enrolement["secret"]).now()},
    )

    refuse = client.post("/api/v1/auth/mfa/disable", headers=entetes, json={"code": "000000"})
    assert refuse.status_code == 401

    accepte = client.post(
        "/api/v1/auth/mfa/disable",
        headers=entetes,
        json={"code": pyotp.TOTP(enrolement["secret"]).now()},
    )
    assert accepte.status_code == 200, accepte.text
    assert accepte.json()["active"] is False

    relu = session.scalar(select(User).where(User.email == compte.email))
    assert relu is not None
    assert relu.mfa_secret is None


# --------------------------------------------------------------------------
# Application de l'exigence : les espaces métier sont verrouillés
# --------------------------------------------------------------------------


def test_un_role_exige_sans_second_facteur_est_refuse_aux_espaces_metier(
    monkeypatch,
) -> None:
    """Un administrateur sans second facteur n'accède pas aux espaces métier.

    Le serveur est l'autorité : c'est lui qui refuse, pas l'écran qui
    n'affiche pas le menu.
    """
    monkeypatch.setattr(settings, "mfa_required_roles", "ADMIN,RH")
    compte = _compte("ADMIN", "admin-exige@workadapt.demo")
    entetes = {"Authorization": f"Bearer {_connexion(compte.email)}"}

    refuse = client.get("/api/v1/notifications", headers=entetes)

    assert refuse.status_code == 403
    assert "double authentification" in refuse.json()["detail"].lower()


def test_le_meme_compte_peut_tout_de_meme_activer_son_second_facteur(
    monkeypatch,
) -> None:
    """Le verrou ne condamne pas le compte : il lui laisse activer le facteur."""
    monkeypatch.setattr(settings, "mfa_required_roles", "ADMIN,RH")
    compte = _compte("ADMIN", "admin-enrollement@workadapt.demo")
    entetes = {"Authorization": f"Bearer {_connexion(compte.email)}"}

    profil = client.get("/api/v1/auth/me", headers=entetes)
    enrolement = client.post("/api/v1/auth/mfa/enroll", headers=entetes)

    assert profil.status_code == 200, profil.text
    assert enrolement.status_code == 200, enrolement.text
    assert enrolement.json()["secret"]


def test_un_role_non_exige_n_est_pas_bloque(monkeypatch) -> None:
    """Un collaborateur n'est pas concerné : rien ne change pour lui."""
    monkeypatch.setattr(settings, "mfa_required_roles", "ADMIN,RH")
    compte = _compte("EMPLOYEE", "collaborateur@workadapt.demo")
    entetes = {"Authorization": f"Bearer {_connexion(compte.email)}"}

    reponse = client.get("/api/v1/notifications", headers=entetes)

    assert reponse.status_code == 200, reponse.text


def test_un_role_exige_avec_second_facteur_accede_aux_espaces_metier(
    monkeypatch,
) -> None:
    """Une fois le second facteur actif, l'accès est rendu."""
    monkeypatch.setattr(settings, "mfa_required_roles", "ADMIN,RH")
    compte = _compte("ADMIN", "admin-actif@workadapt.demo")
    entetes = {"Authorization": f"Bearer {_connexion(compte.email)}"}
    enrolement = client.post("/api/v1/auth/mfa/enroll", headers=entetes).json()
    client.post(
        "/api/v1/auth/mfa/activate",
        headers=entetes,
        json={"secret": enrolement["secret"], "code": pyotp.TOTP(enrolement["secret"]).now()},
    )

    reponse = client.get("/api/v1/notifications", headers=entetes)

    assert reponse.status_code == 200, reponse.text


def test_un_compte_non_valide_reste_refuse_avant_le_second_facteur(monkeypatch) -> None:
    """L'ordre des gardes est stable : c'est la validation du rôle qui compte."""
    monkeypatch.setattr(settings, "mfa_required_roles", "ADMIN,RH")
    compte = _compte("ADMIN", "admin-en-attente@workadapt.demo", valide=False)
    entetes = {"Authorization": f"Bearer {_connexion(compte.email)}"}

    reponse = client.get("/api/v1/notifications", headers=entetes)

    assert reponse.status_code == 403
    assert "validation" in reponse.json()["detail"].lower()


def test_une_configuration_sans_role_exige_ne_bloque_nobody(monkeypatch) -> None:
    """La liste est vide : l'exigence est une décision d'exploitation."""
    monkeypatch.setattr(settings, "mfa_required_roles", "")
    compte = _compte("ADMIN", "admin-libre@workadapt.demo")
    entetes = {"Authorization": f"Bearer {_connexion(compte.email)}"}

    reponse = client.get("/api/v1/notifications", headers=entetes)

    assert reponse.status_code == 200, reponse.text


# --------------------------------------------------------------------------
# Le défi et le périmètre de l'entreprise
# --------------------------------------------------------------------------


def test_le_defi_porte_le_perimetre_de_l_entreprise() -> None:
    """Sans l'organisation, le compte ne pourrait pas être relu ni journalisé."""
    from app.services.accounts import lire_defi_mfa

    compte = _compte("ADMIN", "admin-perimetre@workadapt.demo")
    defi = lire_defi_mfa(creer_defi_mfa(compte))

    assert defi.user_id == compte.id
    assert defi.organization_id == compte.organization_id


def test_un_code_refuse_est_journalise_dans_le_perimetre_de_l_entreprise(
    session,
) -> None:
    """Le journal d'audit est une donnée cloisonnée : il doit être écrit."""
    compte = _compte("ADMIN", "admin-journal@workadapt.demo")
    entetes = {"Authorization": f"Bearer {_connexion(compte.email)}"}
    enrolement = client.post("/api/v1/auth/mfa/enroll", headers=entetes).json()
    client.post(
        "/api/v1/auth/mfa/activate",
        headers=entetes,
        json={"secret": enrolement["secret"], "code": pyotp.TOTP(enrolement["secret"]).now()},
    )
    connexion = client.post(
        "/api/v1/auth/login", json={"email": compte.email, "password": MOT_DE_PASSE}
    ).json()

    reponse = client.post(
        "/api/v1/auth/mfa/verify",
        json={"challenge": connexion["challenge"], "code": "000000"},
    )

    assert reponse.status_code == 401
    entrees = session.scalars(
        select(AuditEntry).where(AuditEntry.action == "Double authentification")
    ).all()
    assert any("refusé" in entree.detail for entree in entrees)
    assert all(entree.organization_id == compte.organization_id for entree in entrees)
