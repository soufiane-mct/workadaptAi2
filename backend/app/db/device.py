"""Provisionnement d'un poste de collecte.

Commande d'exploitation : elle rattache un poste émetteur au collaborateur
indiqué et lui délivre son jeton de synchronisation.

Usage :

    python -m app.db.device --email employe@exemple.fr

Le jeton n'est affiché qu'une seule fois : le serveur n'en conserve que
l'empreinte SHA-256. Il doit ensuite être transmis au poste via la variable
d'environnement `WORKADAPT_TOKEN` ; il ne s'écrit jamais dans un fichier.

Le refus est la règle : un poste déjà rattaché à un autre collaborateur est
toujours refusé, et la réémission d'un jeton pour un poste déjà connu exige
l'option `--force`.

La commande s'exécute avec les droits d'accès à la base de données : elle
n'ouvre pas de session et ne modifie aucun mot de passe.
"""

import argparse
import hashlib
import socket
import sys
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import SessionLocal
from app.core.tenant import organisation_installation, poser_organization
from app.models import AuditEntry, Device, User
from app.services.collection import DeviceAlreadyRegistered, register_device

ACTION_AUDIT = "Provisionnement appareil de collecte"
ACTEUR_AUDIT = "Provisionnement d'appareil en ligne de commande"


def device_id_par_defaut() -> str:
    """Identifiant du poste, calculé comme le fait le collecteur.

    Le collecteur hache le nom de la machine (`sha256(nom)[:16]`) : la même
    règle est appliquée ici pour que le poste enregistré soit reconnu sans
    copier d'identifiant à la main. Si le collecteur est configuré avec un
    `device_name` explicite, l'identifiant attendu doit être passé avec
    `--device-id`.
    """
    nom = socket.gethostname() or "unknown-device"
    return hashlib.sha256(nom.encode("utf-8")).hexdigest()[:16]


def _compte(session: Session, email: str) -> User | None:
    """Compte portant cette adresse e-mail, s'il existe."""
    return session.scalar(select(User).where(User.email == email))


def _poste_existant(session: Session, device_id: str) -> Device | None:
    """Poste déjà enregistré sous cet identifiant, s'il existe."""
    return session.scalar(select(Device).where(Device.device_id == device_id))


def _journaliser(session: Session, device: Device, detail: str) -> None:
    """Trace la décision dans l'audit : toute action sensible est traçable."""
    session.add(
        AuditEntry(
            actor=ACTEUR_AUDIT,
            action=ACTION_AUDIT,
            target=str(device.id),
            detail=detail,
            employee_id=device.employee_id,
            at=datetime.now(UTC),
        )
    )


def provisionner(
    session: Session,
    *,
    email: str,
    device_id: str,
    label: str | None,
    platform: str | None,
    force: bool,
) -> tuple[Device | None, str | None, str]:
    """Rattache le poste au collaborateur et délivre son jeton.

    Renvoie le poste et le jeton en clair lors du succès, ou un motif de
    refus. Le jeton n'est stocké que sous forme d'empreinte : il n'est
    jamais réécrit ni consultable ensuite.
    """
    # Le poste est rattaché dans l'organisation du compte : le jeton de
    # synchronisation portera cette organisation, et les événements
    # collectés seront imputés à la bonne entreprise.
    organisation = organisation_installation(session)
    session.commit()
    poser_organization(organisation)

    compte = _compte(session, email)
    if compte is None:
        return None, None, "Aucun compte ne porte cette adresse e-mail."
    if not compte.is_active:
        return None, None, "Ce compte est désactivé : le poste ne peut pas être rattaché."
    if compte.role_validated_at is None:
        return (
            None,
            None,
            (
                "Le rôle de ce compte n'est pas encore validé : "
                "un poste de collecte ne peut pas être rattaché."
            ),
        )
    if not compte.employee_id:
        return (
            None,
            None,
            (
                "Ce compte n'a pas d'espace collaborateur : "
                "un poste de collecte ne peut pas être rattaché."
            ),
        )

    existant = _poste_existant(session, device_id)
    if existant is not None and existant.employee_id != compte.employee_id:
        return (
            None,
            None,
            ("Ce poste est déjà rattaché à un autre collaborateur : le rattachement est refusé."),
        )
    if existant is not None and not force:
        return (
            None,
            None,
            ("Ce poste est déjà enregistré : utilisez --force pour réémettre son jeton."),
        )

    try:
        device, token = register_device(
            session,
            compte.employee_id,
            device_id,
            label,
            platform,
        )
    except DeviceAlreadyRegistered:
        return (
            None,
            None,
            ("Ce poste est déjà rattaché à un autre collaborateur : le rattachement est refusé."),
        )

    if existant is None:
        detail = f"Poste de collecte enregistré ({device_id})"
    else:
        detail = f"Jeton de synchronisation réémis pour le poste {device_id}"
    _journaliser(session, device, detail)
    session.commit()
    session.refresh(device)
    return device, token, detail


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Rattache un poste de collecte et délivre son jeton de synchronisation."
    )
    parser.add_argument(
        "--email",
        required=True,
        help="adresse e-mail du collaborateur propriétaire du poste",
    )
    parser.add_argument(
        "--device-id",
        default=None,
        help="identifiant du poste (par défaut : sha256(nom de la machine)[:16])",
    )
    parser.add_argument(
        "--label",
        default=None,
        help="libellé lisible du poste (par exemple : « Poste bureau »)",
    )
    parser.add_argument(
        "--platform",
        default=None,
        help="système d'exploitation du poste (par exemple : windows)",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="réémet le jeton d'un poste déjà enregistré pour ce collaborateur",
    )
    args = parser.parse_args()

    email = args.email.strip().lower()
    device_id = (args.device_id or device_id_par_defaut()).strip()
    if len(device_id) < 4:
        print("Provisionnement refusé : l'identifiant du poste doit faire au moins 4 caractères.")
        return 1

    with SessionLocal() as session:
        device, token, message = provisionner(
            session,
            email=email,
            device_id=device_id,
            label=args.label,
            platform=args.platform,
            force=args.force,
        )

    if device is None or token is None:
        print(f"Provisionnement refusé : {message}")
        return 1

    print(f"{message}.")
    print(f"Identifiant du poste : {device.device_id}")
    print(f"Jeton de synchronisation : {token}")
    print("Ce jeton n'est affiché qu'une fois : le serveur n'en conserve que l'empreinte.")
    print()
    print("Pour activer la synchronisation sur ce poste :")
    print("  1. créer data/config.local.json :")
    print(
        '     {"sync": {"enabled": true, '
        '"endpoint": "http://127.0.0.1:8010/api/v1/collecte/evenements"}}'
    )
    print("  2. dans le terminal du poste :")
    print(f'     $env:WORKADAPT_TOKEN = "{token}"')
    print("  3. lancer le collecteur :")
    print("     python .\\workadapt_agent.py --config .\\data\\config.local.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
