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
    Device,
    EmployeeProfile,
    User,
)
from app.services import analysis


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


def _competences_declarees(profil: EmployeeProfile) -> list[str]:
    """Outils et compétences déclarés par le collaborateur.

    La déclaration vient du profil (liste d'outils et CV) : c'est une
    affirmation du collaborateur, pas une observation.
    """
    declarations: list[str] = []
    for outil in list(profil.tools or []):
        declarations.append(str(outil))
    cv = profil.cv or {}
    for competence in list(cv.get("skills") or []):
        declarations.append(str(competence))
    return declarations


def modifier_profil(
    session: Session, profil: EmployeeProfile, changements: dict[str, object]
) -> EmployeeProfile:
    """Applique les champs modifiables par le collaborateur lui-même.

    Les compétences déclarées alimentent l'analyse : une déclaration produit
    une estimation datée et un écart vérifié, mais elle ne prouve jamais la
    maîtrise et ne touche jamais une estimation évaluée ou certifiée.
    """
    for champ, valeur in changements.items():
        if valeur is not None:
            setattr(profil, champ, valeur)
    session.flush()
    analysis.declarer(session, profil.employee_id, _competences_declarees(profil))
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


def _revoquer_jetons(session: Session, employee_id: str) -> int:
    """Révoque les jetons de synchronisation des postes d'un collaborateur.

    Le retrait du consentement est immédiat : les postes cessent d'émettre
    dès la revocation. La ligne du poste est conservée, seule son empreinte
    de jeton disparaît.
    """
    postes = session.scalars(select(Device).where(Device.employee_id == employee_id)).all()
    revoques = 0
    for poste in postes:
        if poste.sync_token_hash is not None:
            poste.sync_token_hash = None
            revoques += 1
    return revoques


def modifier_consentement(
    session: Session,
    employee_id: str,
    collect: bool | None,
    share_with_supervisor: bool | None,
    raison: str | None,
) -> Consent:
    """Modifie un consentement et journalise le changement.

    Le retrait du consentement de collecte applique une politique explicite :

    - **arrêt immédiat** : les jetons des postes sont révoqués, plus aucun
      relevé n'est accepté ;
    - **suspension, pas suppression** : les écarts d'exposition sont
      suspendus, les données restent en place ;
    - **fenêtre d'analyse bornée** : l'analyse ne repart que sur les faits
      postérieurs au rétablissement ;
    - **traçabilité** : la décision est journalisée.

    Le rétablissement du consentement réactive les écarts suspendus et
    redonne un accès au fil des observations. Le collaborateur doit
    réenregistrer son poste pour obtenir un nouveau jeton : l'autorisation
    d'émission est toujours explicite.
    """
    consentement = consentement_de(session, employee_id)
    collecte_avant = consentement.collect
    if collect is not None:
        consentement.collect = collect

    if share_with_supervisor is not None:
        consentement.share_with_supervisor = share_with_supervisor

    jetons_revoques = 0
    ecarts_suspendus = 0
    if not consentement.collect and collecte_avant:
        jetons_revoques = _revoquer_jetons(session, employee_id)
        ecarts_suspendus = analysis.suspendre_expositions(session, employee_id)
    elif consentement.collect and not collecte_avant:
        analysis.retablir_expositions(session, employee_id)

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
                + (
                    f" · {jetons_revoques} jeton(s) de poste révoqué(s), "
                    f"{ecarts_suspendus} écart(s) d'exposition suspendu(s), "
                    "aucune donnée supprimée"
                    if jetons_revoques or ecarts_suspendus
                    else ""
                )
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
