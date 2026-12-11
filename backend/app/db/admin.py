"""Provisionnement du premier administrateur.

Commande d'exploitation : elle crée le compte administrateur racine d'une
installation mono-entreprise. Le compte provisionné porte la source de rôle
`DEMO` : c'est la racine plateforme, seule habilitée à valider un compte
administrateur.

Usage :

    python -m app.db.admin --email admin@exemple.fr --password "MotDePasse2026!"

Le refus est la règle : si un administrateur existe déjà, la commande
s'arrête, sauf option `--force` qui réinitialise le compte concerné.

Le produit est mono-entreprise : aucune entité entreprise n'existe, le
provisionnement ne porte donc que sur le compte et ses informations
professionnelles.
"""

import argparse
import sys
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import SessionLocal
from app.core.security import check_password_policy, hash_password
from app.core.tenant import organisation_installation, poser_organization
from app.models import AuditEntry, User
from app.models.enums import Role, RoleSource

ACTION_AUDIT = "Provisionnement administrateur"


def _compte_existant(session: Session, email: str) -> User | None:
    """Compte portant cette adresse e-mail, s'il existe."""
    return session.scalar(select(User).where(User.email == email))


def _administrateur_existant(session: Session) -> User | None:
    """Premier administrateur présent dans la base, s'il y en a un."""
    return session.scalar(select(User).where(User.role == Role.ADMIN).order_by(User.created_at))


def _journaliser(session: Session, user: User, detail: str) -> None:
    """Trace la décision dans l'audit : toute action sensible est traçable."""
    session.add(
        AuditEntry(
            actor="Provisionnement en ligne de commande",
            action=ACTION_AUDIT,
            target=str(user.id),
            detail=detail,
            employee_id=user.employee_id,
            at=datetime.now(UTC),
        )
    )


def provisionner(
    session: Session,
    email: str,
    password: str,
    full_name: str,
    department: str | None,
    job_title: str | None,
    force: bool,
) -> tuple[User | None, str]:
    """Crée ou réinitialise le compte administrateur.

    Renvoie le compte créé ou réinitialisé, ou un message d'explication
    lorsque l'opération est refusée.
    """
    policy_error = check_password_policy(password)
    if policy_error:
        return None, policy_error

    # L'administrateur provisionné appartient à l'organisation de
    # l'installation : c'est la racine plateforme de cette entreprise.
    organisation = organisation_installation(session)
    session.commit()
    poser_organization(organisation)

    existant = _compte_existant(session, email)
    if existant is not None and not force:
        return None, "Un compte utilise déjà cette adresse e-mail."

    if existant is None and not force and _administrateur_existant(session) is not None:
        return None, "Un administrateur existe déjà : la provisionnement est refusée."

    now = datetime.now(UTC)
    if existant is not None:
        existant.password_hash = hash_password(password)
        existant.role = Role.ADMIN
        existant.role_source = RoleSource.DEMO
        existant.role_validated_at = now
        existant.role_rejection_reason = None
        existant.is_active = True
        if full_name:
            existant.full_name = full_name
        if department:
            existant.department = department
        if job_title:
            existant.job_title = job_title
        _journaliser(
            session,
            existant,
            f"Compte administrateur réinitialisé ({existant.email})",
        )
        session.commit()
        session.refresh(existant)
        return existant, "Compte administrateur réinitialisé."

    user = User(
        email=email,
        password_hash=hash_password(password),
        role=Role.ADMIN,
        role_source=RoleSource.DEMO,
        role_validated_at=now,
        employee_id=None,
        full_name=full_name,
        department=department,
        job_title=job_title,
        is_active=True,
    )
    session.add(user)
    session.flush()
    _journaliser(session, user, f"Compte administrateur provisionné ({user.email})")
    session.commit()
    session.refresh(user)
    return user, "Compte administrateur provisionné."


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Provisionnement du premier administrateur (racine plateforme)."
    )
    parser.add_argument("--email", required=True, help="adresse e-mail du compte administrateur")
    parser.add_argument("--password", required=True, help="mot de passe du compte administrateur")
    parser.add_argument(
        "--full-name",
        default="",
        help="nom complet affiché (par défaut : la partie locale de l'adresse e-mail)",
    )
    parser.add_argument("--department", default=None, help="service de rattachement")
    parser.add_argument("--job-title", default=None, help="intitulé du poste")
    parser.add_argument(
        "--force",
        action="store_true",
        help="réinitialise le compte même si un administrateur existe déjà",
    )
    args = parser.parse_args()

    email = args.email.strip().lower()
    full_name = args.full_name.strip() or email.split("@")[0]

    with SessionLocal() as session:
        user, message = provisionner(
            session,
            email=email,
            password=args.password,
            full_name=full_name,
            department=args.department,
            job_title=args.job_title,
            force=args.force,
        )

    if user is None:
        print(f"Provisionnement refusé : {message}")
        return 1
    print(f"{message} Adresse : {user.email}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
