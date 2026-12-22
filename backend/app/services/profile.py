"""Profil du collaborateur et consentements.

Un collaborateur ne lit et ne modifie que son propre profil : l'identité
provient du jeton, jamais d'un paramètre d'URL.
"""

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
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
            ai_transfer=False,
        )
        session.add(consentement)
        session.commit()
        session.refresh(consentement)
    return consentement


def consentement_ia(session: Session, employee_id: str) -> bool:
    """Vrai si le collaborateur a consenti au transfert vers le fournisseur IA.

    C'est l'accord **distinct** du transfert vers Groq (hors Union
    européenne). Il ne se déduit ni de la collecte, ni du partage avec
    l'encadrant : il est accordé, ou il ne l'est pas.
    """
    consentement = session.scalar(select(Consent).where(Consent.employee_id == employee_id))
    if consentement is None:
        return False
    return bool(consentement.ai_transfer)


def transfert_ia_autorise(session: Session, employee_id: str) -> bool:
    """Vrai si des données réelles peuvent être transférées au fournisseur IA.

    Deux conditions sont **cumulatives** :

    1. le collaborateur a consenti explicitement au transfert vers le
       fournisseur IA (Groq, hors Union européenne) ;
    2. la **rétention zéro** (ZDR) du compte fournisseur est prouvée. Tant
       qu'elle ne l'est pas, le drapeau `llm_allow_real_data` reste à
       `False` et aucune donnée réelle ne sort du serveur.

    Cette fonction est le **filet du côté serveur** : le worker revérifie
    le consentement avant chaque appel, et le fournisseur refuse
    lui-même tout envoi de données réelles lorsque le ZDR n'est pas
    prouvé. Trois verrous, pour un seul flux.
    """
    if not settings.llm_allow_real_data:
        return False
    return consentement_ia(session, employee_id)


def chemin_transfert_ia(session: Session, employee_id: str) -> tuple[bool, bool]:
    """Chemin de transfert retenu pour un appel IA, et son caractère.

    Renvoie un couple `(autorisé, données_réelles)` :

    - **organisation déclarée synthétique** — l'appel est autorisé, et la
      charge utile est déclarée synthétique : les données de cette
      organisation sont, par déclaration explicite, des données
      inventées. C'est le chemin qui permet d'exercer les agents sur une
      installation de démonstration, sans que rien de réel ne sorte du
      serveur. La **rétention zéro** n'y est pas exigée : elle protège des
      données personnelles, et il n'y en a pas ;
    - **autre organisation** — l'appel n'est autorisé que si le
      collaborateur a consenti au transfert **et** que la rétention zéro
      du compte fournisseur est prouvée. La charge utile est alors réelle,
      et le garde-fou « fail-closed » du fournisseur s'applique.

    Dans les deux cas, le **consentement du collaborateur** est exigé : il
    porte sur le transfert lui-même, vers un tiers identifiable, et il
    reste la décision du collaborateur — y compris sur une installation
    synthétique. C'est lui qui permet de **retirer** son accord à tout
    moment, et ce retrait est toujours respecté.

    La décision est prise **côté serveur** : le navigateur ne choisit
    jamais le chemin, et ne peut pas déclarer lui-même qu'une charge utile
    est synthétique.
    """
    from app.core.tenant import organisation_synthetique

    if not consentement_ia(session, employee_id):
        # Sans accord, rien ne part : la charge utile est présumée réelle,
        # et le refus est explicite.
        return False, True
    if organisation_synthetique(session):
        return True, False
    return transfert_ia_autorise(session, employee_id), True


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


def _annuler_travaux_ia(session: Session, employee_id: str) -> int:
    """Annule les travaux d'agents en attente d'un collaborateur.

    Le retrait du consentement IA doit être **immédiat** : un travail resté
    en file serait traité plus tard, par le worker, et partirait alors
    vers le fournisseur alors que le collaborateur a retiré son accord.

    Seuls les travaux **en attente** sont annulés. Un travail déjà en
    cours a déjà consommé un appel : il est tracé, et son résultat reste
    attaché au collaborateur.
    """
    from app.models import AgentJob
    from app.models.enums import AgentJobStatus

    travaux = session.scalars(
        select(AgentJob).where(
            AgentJob.employee_id == employee_id,
            AgentJob.status == AgentJobStatus.PENDING,
        )
    ).all()
    for travail in travaux:
        travail.status = AgentJobStatus.CANCELLED
        travail.error_code = "CONSENTEMENT_IA_RETIRE"
    return len(travaux)


def modifier_consentement(
    session: Session,
    employee_id: str,
    collect: bool | None,
    share_with_supervisor: bool | None,
    raison: str | None,
    ai_transfer: bool | None = None,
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

    Le retrait du consentement **IA** est lui aussi immédiat : les travaux
    d'agents encore en attente sont annulés, pour qu'aucun appel ne
    parte vers le fournisseur après le retrait.
    """
    consentement = consentement_de(session, employee_id)
    collecte_avant = consentement.collect
    transfert_avant = consentement.ai_transfer
    if collect is not None:
        consentement.collect = collect

    if share_with_supervisor is not None:
        consentement.share_with_supervisor = share_with_supervisor

    if ai_transfer is not None:
        consentement.ai_transfer = ai_transfer

    jetons_revoques = 0
    ecarts_suspendus = 0
    travaux_annules = 0
    if not consentement.collect and collecte_avant:
        jetons_revoques = _revoquer_jetons(session, employee_id)
        ecarts_suspendus = analysis.suspendre_expositions(session, employee_id)
        from app.services.activitywatch import desactiver_collecteur

        desactiver_collecteur(
            session, employee_id, "Consentement de collecte retiré."
        )
    elif consentement.collect and not collecte_avant:
        analysis.retablir_expositions(session, employee_id)
        from app.services.activitywatch import oublier_erreur_consentement

        oublier_erreur_consentement(session, employee_id)

    if not consentement.ai_transfer and transfert_avant:
        travaux_annules = _annuler_travaux_ia(session, employee_id)

    session.add(
        ConsentEvent(
            employee_id=employee_id,
            collect=consentement.collect,
            share_with_supervisor=consentement.share_with_supervisor,
            ai_transfer=consentement.ai_transfer,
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
                f" · transfert IA (Groq, hors UE) : "
                f"{'autorisé' if consentement.ai_transfer else 'refusé'}"
                + (
                    f" · {jetons_revoques} jeton(s) de poste révoqué(s), "
                    f"{ecarts_suspendus} écart(s) d'exposition suspendu(s), "
                    "aucune donnée supprimée"
                    if jetons_revoques or ecarts_suspendus
                    else ""
                )
                + (
                    f" · {travaux_annules} travail(s) d'agent annulé(s), "
                    "aucun appel ne partira vers le fournisseur"
                    if travaux_annules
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
