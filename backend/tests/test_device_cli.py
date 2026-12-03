"""Provisionnement d'un poste de collecte : jeton de synchronisation et refus.

Le jeton n'est affiché qu'une fois : le serveur n'en conserve que l'empreinte.
Les refus sont motivés : un poste ne peut jamais être rattaché à un autre
collaborateur, et le compte doit être actif, validé et doté d'un espace
collaborateur.
"""

import hashlib
import socket
import sys

from sqlalchemy import select

from app.core.security import hash_password
from app.db.device import device_id_par_defaut, main, provisionner
from app.db.seed import EMPLOYEE_ID, seed
from app.models import AuditEntry, Device, User
from app.models.enums import Role, RoleSource
from app.services.collection import resolve_device

MOT_DE_PASSE = "Demo2026!"
EMAIL_EMPLOYE = "soufiane.mechta@workadapt.demo"
EMAIL_RH = "kawtar.souiyah@workadapt.demo"
POSTE = "b76e47ece79d992d"
AUTRE_POSTE = "a1b2c3d4e5f60718"


def creer_employe(session, email: str, employee_id: str) -> User:
    """Second collaborateur validé, pour éprouver le cloisonnement des postes."""
    compte = User(
        email=email,
        password_hash=hash_password(MOT_DE_PASSE),
        role=Role.EMPLOYEE,
        role_source=RoleSource.ADMIN,
        role_validated_at=session.scalar(select(User.created_at)),
        employee_id=employee_id,
        full_name="Camille Durand",
        is_active=True,
    )
    session.add(compte)
    session.commit()
    session.refresh(compte)
    return compte


# --- Succès ------------------------------------------------------------------


def test_le_jeton_est_delivre_et_stocke_sous_forme_d_empreinte(session) -> None:
    seed(session, MOT_DE_PASSE)

    device, token, _message = provisionner(
        session,
        email=EMAIL_EMPLOYE,
        device_id=POSTE,
        label="Poste bureau",
        platform="windows",
        force=False,
    )

    assert device is not None
    assert token
    assert device.employee_id == EMPLOYEE_ID
    assert device.label == "Poste bureau"

    poste = session.scalar(select(Device).where(Device.device_id == POSTE))
    assert poste is not None
    assert poste.sync_token_hash is not None
    assert poste.sync_token_hash != token
    assert resolve_device(session, token).id == device.id


def test_le_jeton_ne_permet_pas_de_retrouver_un_autre_poste(session) -> None:
    seed(session, MOT_DE_PASSE)
    _device, _token, _message = provisionner(
        session,
        email=EMAIL_EMPLOYE,
        device_id=POSTE,
        label=None,
        platform=None,
        force=False,
    )

    poste = session.scalar(select(Device).where(Device.device_id == POSTE))
    assert poste is not None
    assert poste.sync_token_hash is not None
    assert poste.sync_token_hash != POSTE


# --- Refus -------------------------------------------------------------------


def test_refus_compte_inconnu(session) -> None:
    device, token, message = provisionner(
        session,
        email="personne@exemple.fr",
        device_id=POSTE,
        label=None,
        platform=None,
        force=False,
    )

    assert device is None
    assert token is None
    assert "adresse e-mail" in message


def test_refus_compte_inactif(session) -> None:
    seed(session, MOT_DE_PASSE)
    compte = session.scalar(select(User).where(User.email == EMAIL_EMPLOYE))
    assert compte is not None
    compte.is_active = False
    session.commit()

    device, token, message = provisionner(
        session,
        email=EMAIL_EMPLOYE,
        device_id=POSTE,
        label=None,
        platform=None,
        force=False,
    )

    assert device is None
    assert token is None
    assert "désactivé" in message


def test_refus_role_non_valide(session) -> None:
    compte = User(
        email="camille.durand@workadapt.demo",
        password_hash=hash_password(MOT_DE_PASSE),
        role=Role.EMPLOYEE,
        role_source=RoleSource.SELF,
        role_validated_at=None,
        employee_id="emp-0002",
        full_name="Camille Durand",
        is_active=True,
    )
    session.add(compte)
    session.commit()

    device, token, message = provisionner(
        session,
        email="camille.durand@workadapt.demo",
        device_id=POSTE,
        label=None,
        platform=None,
        force=False,
    )

    assert device is None
    assert token is None
    assert "validé" in message


def test_refus_compte_sans_espace_collaborateur(session) -> None:
    seed(session, MOT_DE_PASSE)

    device, token, message = provisionner(
        session,
        email=EMAIL_RH,
        device_id=POSTE,
        label=None,
        platform=None,
        force=False,
    )

    assert device is None
    assert token is None
    assert "espace collaborateur" in message


def test_refus_poste_deja_rattache_a_un_autre_collaborateur(session) -> None:
    seed(session, MOT_DE_PASSE)
    creer_employe(session, "camille.durand@workadapt.demo", "emp-0002")

    _device, _token, _message = provisionner(
        session,
        email="camille.durand@workadapt.demo",
        device_id=POSTE,
        label=None,
        platform=None,
        force=False,
    )

    device, token, message = provisionner(
        session,
        email=EMAIL_EMPLOYE,
        device_id=POSTE,
        label=None,
        platform=None,
        force=False,
    )

    assert device is None
    assert token is None
    assert "autre collaborateur" in message


def test_reemission_refusee_sans_force(session) -> None:
    seed(session, MOT_DE_PASSE)
    _device, _token, _message = provisionner(
        session,
        email=EMAIL_EMPLOYE,
        device_id=POSTE,
        label=None,
        platform=None,
        force=False,
    )

    device, token, message = provisionner(
        session,
        email=EMAIL_EMPLOYE,
        device_id=POSTE,
        label=None,
        platform=None,
        force=False,
    )

    assert device is None
    assert token is None
    assert "--force" in message


def test_force_reemission_un_nouveau_jeton_et_invalide_l_ancien(session) -> None:
    seed(session, MOT_DE_PASSE)
    _device, ancien, _message = provisionner(
        session,
        email=EMAIL_EMPLOYE,
        device_id=POSTE,
        label=None,
        platform=None,
        force=False,
    )

    device, nouveau, _message = provisionner(
        session,
        email=EMAIL_EMPLOYE,
        device_id=POSTE,
        label=None,
        platform=None,
        force=True,
    )

    assert device is not None
    assert nouveau
    assert nouveau != ancien
    assert resolve_device(session, nouveau).id == device.id
    assert session.scalar(select(Device).where(Device.sync_token_hash == ancien)) is None


# --- Traçabilité -------------------------------------------------------------


def test_la_provision_est_journalisee_dans_l_audit(session) -> None:
    seed(session, MOT_DE_PASSE)

    device, _token, _message = provisionner(
        session,
        email=EMAIL_EMPLOYE,
        device_id=POSTE,
        label=None,
        platform=None,
        force=False,
    )
    assert device is not None

    entrees = session.scalars(
        select(AuditEntry).where(AuditEntry.action == "Provisionnement appareil de collecte")
    ).all()

    assert len(entrees) == 1
    assert entrees[0].employee_id == EMPLOYEE_ID
    assert entrees[0].target == str(device.id)
    assert POSTE in entrees[0].detail


# --- Ligne de commande -------------------------------------------------------


def test_identifiant_par_defaut_suit_la_regle_du_collecteur() -> None:
    attendu = hashlib.sha256(socket.gethostname().encode("utf-8")).hexdigest()[:16]

    assert device_id_par_defaut() == attendu
    assert len(device_id_par_defaut()) == 16


def test_la_ligne_de_commande_refuse_un_compte_inconnu(monkeypatch, capsys) -> None:
    monkeypatch.setattr(sys, "argv", ["device", "--email", "personne@exemple.fr"])

    code = main()

    assert code == 1
    assert "refusé" in capsys.readouterr().out


def test_la_ligne_de_commande_refuse_un_identifiant_trop_court(monkeypatch, capsys) -> None:
    monkeypatch.setattr(
        sys,
        "argv",
        ["device", "--email", EMAIL_EMPLOYE, "--device-id", "ab"],
    )

    code = main()

    assert code == 1
    assert "4 caractères" in capsys.readouterr().out


def test_la_ligne_de_commande_affiche_le_jeton_une_seule_fois(monkeypatch, capsys, session) -> None:
    seed(session, MOT_DE_PASSE)
    monkeypatch.setattr(
        sys,
        "argv",
        ["device", "--email", EMAIL_EMPLOYE, "--device-id", AUTRE_POSTE],
    )

    code = main()
    sortie = capsys.readouterr().out

    assert code == 0
    assert AUTRE_POSTE in sortie
    assert "Jeton de synchronisation" in sortie
    assert "qu'une fois" in sortie
    assert "WORKADAPT_TOKEN" in sortie
