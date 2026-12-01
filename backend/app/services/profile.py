"""Profil du collaborateur et consentements.

Un collaborateur ne lit et ne modifie que son propre profil : l'identité
provient du jeton, jamais d'un paramètre d'URL.
"""

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    AuditEntry,
    Consent,
    ConsentEvent,
    EmployeeProfile,
    User,
)


class UnknownProfile(Exception):
    """Le collaborateur connecté n'a pas encore de profil enregistré."""


def profil_de(session: Session, employee_id: str) -> EmployeeProfile:
    """Profil du collaborateur connecté."""
    profil = session.scalar(
        select(EmployeeProfile).where(EmployeeProfile.employee_id == employee_id)
    )
    if profil is None:
        raise UnknownProfile()
    return profil


def modifier_profil(
    session: Session, profil: EmployeeProfile, changements: dict[str, object]
) -> EmployeeProfile:
    """Applique les champs modifiables par le collaborateur lui-même."""
    for champ, valeur in changements.items():
        if valeur is not None:
            setattr(profil, champ, valeur)
    session.commit()
    session.refresh(profil)
    return profil


def consentement_de(session: Session, employee_id: str) -> Consent:
    """État courant des consentements, créé à la demande s'il manque."""
    consentement = session.scalar(select(Consent).where(Consent.employee_id == employee_id))
    if consentement is None:
        consentement = Consent(
            employee_id=employee_id,
            collect=False,
            share_with_supervisor=False,
        )
        session.add(consentement)
        session.commit()
        session.refresh(consentement)
    return consentement


def modifier_consentement(
    session: Session,
    employee_id: str,
    collect: bool | None,
    share_with_supervisor: bool | None,
    raison: str | None,
) -> Consent:
    """Modifie un consentement et journalise le changement."""
    consentement = consentement_de(session, employee_id)
    if collect is not None:
        consentement.collect = collect
    if share_with_supervisor is not None:
        consentement.share_with_supervisor = share_with_supervisor

    session.add(
        ConsentEvent(
            employee_id=employee_id,
            collect=consentement.collect,
            share_with_supervisor=consentement.share_with_supervisor,
            reason=raison or "Modification depuis l'espace collaborateur",
            changed_at=datetime.now(UTC),
        )
    )
    session.add(
        AuditEntry(
            actor=employee_id,
            action="Modification des consentements",
            target=employee_id,
            detail=(
                f"Collecte : {'activée' if consentement.collect else 'suspendue'} · "
                f"partage superviseur : "
                f"{'activé' if consentement.share_with_supervisor else 'suspendu'}"
            ),
            employee_id=employee_id,
            at=datetime.now(UTC),
        )
    )
    session.commit()
    session.refresh(consentement)
    return consentement


def profil_complet(session: Session, employee_id: str) -> tuple[EmployeeProfile, User]:
    """Profil et compte du collaborateur."""
    profil = profil_de(session, employee_id)
    compte = session.scalar(select(User).where(User.employee_id == employee_id))
    if compte is None:
        raise UnknownProfile()
    return profil, compte
