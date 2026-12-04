"""Espace collaborateur : profil, consentements et compétences."""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import employee_id_de
from app.core.db import get_db
from app.models import Skill, SkillEstimateHistory
from app.schemas.profile import (
    ConsentOut,
    ConsentUpdate,
    ProfileOut,
    ProfileUpdate,
    PurgeReportOut,
    SkillHistoryOut,
)
from app.schemas.skills import GapOut, SkillsOverview
from app.services.profile import (
    UnknownProfile,
    consentement_de,
    modifier_consentement,
    modifier_profil,
    profil_complet,
)
from app.services.purge import purger_collecte
from app.services.skills import competences_du_collaborateur, ecarts_du_collaborateur

router = APIRouter(prefix="/profil", tags=["profil"])


def _vers_schema(profil) -> ProfileOut:
    return ProfileOut(
        employee_id=profil.employee_id,
        first_name=profil.first_name,
        last_name=profil.last_name,
        email=profil.email,
        department=profil.department,
        job_title=profil.job_title,
        domain=profil.domain,
        tools=list(profil.tools or []),
        goals=profil.goals,
        cv=profil.cv,
        past_trainings=list(profil.past_trainings or []),
        preferences=dict(profil.preferences or {}),
        onboarding_completed_at=profil.onboarding_completed_at,
    )


@router.get("", response_model=ProfileOut)
def lire_profil(
    employee_id: str = Depends(employee_id_de),
    session: Session = Depends(get_db),
) -> ProfileOut:
    """Profil du collaborateur connecté."""
    try:
        profil, _compte = profil_complet(session, employee_id)
    except UnknownProfile as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Profil introuvable.",
        ) from error
    return _vers_schema(profil)


@router.patch("", response_model=ProfileOut)
def modifier_le_profil(
    donnees: ProfileUpdate,
    employee_id: str = Depends(employee_id_de),
    session: Session = Depends(get_db),
) -> ProfileOut:
    """Met à jour les informations gérées par le collaborateur lui-même."""
    try:
        profil, _compte = profil_complet(session, employee_id)
    except UnknownProfile as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Profil introuvable.",
        ) from error

    modifications = donnees.model_dump(exclude_none=True)
    profil = modifier_profil(session, profil, modifications)
    return _vers_schema(profil)


@router.get("/consentements", response_model=ConsentOut)
def lire_consentements(
    employee_id: str = Depends(employee_id_de),
    session: Session = Depends(get_db),
) -> ConsentOut:
    """État des deux consentements du collaborateur."""
    consentement = consentement_de(session, employee_id)
    return ConsentOut(
        employee_id=consentement.employee_id,
        collect=consentement.collect,
        share_with_supervisor=consentement.share_with_supervisor,
    )


@router.put("/consentements", response_model=ConsentOut)
def modifier_consentements(
    donnees: ConsentUpdate,
    employee_id: str = Depends(employee_id_de),
    session: Session = Depends(get_db),
) -> ConsentOut:
    """Suspend ou rétablit la collecte et le partage avec le superviseur."""
    consentement = modifier_consentement(
        session,
        employee_id,
        donnees.collect,
        donnees.share_with_supervisor,
        donnees.reason,
    )
    return ConsentOut(
        employee_id=consentement.employee_id,
        collect=consentement.collect,
        share_with_supervisor=consentement.share_with_supervisor,
    )


@router.get("/competences", response_model=SkillsOverview)
def lire_competences(
    employee_id: str = Depends(employee_id_de),
    session: Session = Depends(get_db),
) -> SkillsOverview:
    """Compétences et écarts du collaborateur connecté."""
    return SkillsOverview(
        employee_id=employee_id,
        skills=competences_du_collaborateur(session, employee_id),
        gaps=ecarts_du_collaborateur(session, employee_id),
    )


@router.delete("/collecte", response_model=PurgeReportOut)
def purger_les_donnees_de_collecte(
    employee_id: str = Depends(employee_id_de),
    session: Session = Depends(get_db),
) -> PurgeReportOut:
    """Purge volontaire des données de collecte du collaborateur connecté.

    La purge est irréversible pour les données de collecte : elle n'efface
    que les données brutes et ce qui n'en dérive pas (écarts d'exposition,
    estimations placeholder, historique hors vérification, notifications
    d'exposition). Les consentements, le journal d'audit, les niveaux
    vérifiés, l'historique de formation et les certificats sont conservés.

    L'opération est journalisée dans l'audit.
    """
    rapport = purger_collecte(session, employee_id)
    return PurgeReportOut(
        employee_id=rapport.employee_id,
        total_supprime=rapport.total_supprime,
        evenements_supprimes=rapport.evenements_supprimes,
        executions_supprimees=rapport.executions_supprimees,
        preuves_supprimees=rapport.preuves_supprimees,
        ecarts_supprimes=rapport.ecarts_supprimes,
        estimations_supprimees=rapport.estimations_supprimees,
        historique_supprime=rapport.historique_supprime,
        notifications_supprimees=rapport.notifications_supprimees,
        jetons_revoques=rapport.jetons_revoques,
        conservees=rapport.conservees,
    )


@router.get("/ecarts", response_model=list[GapOut])
def lire_ecarts(
    employee_id: str = Depends(employee_id_de),
    session: Session = Depends(get_db),
) -> list[GapOut]:
    """Écarts actionnables du collaborateur connecté."""
    return ecarts_du_collaborateur(session, employee_id)


@router.get("/competences/historique", response_model=list[SkillHistoryOut])
def lire_historique(
    employee_id: str = Depends(employee_id_de),
    session: Session = Depends(get_db),
) -> list[SkillHistoryOut]:
    """Historique des niveaux du collaborateur connecté.

    Chaque évolution est conservée : elle explique d'où vient le niveau
    affiché et à quoi elle est due (observation, formation, évaluation).
    """
    lignes = session.execute(
        select(SkillEstimateHistory, Skill)
        .join(Skill, Skill.id == SkillEstimateHistory.skill_id)
        .where(SkillEstimateHistory.employee_id == employee_id)
        .order_by(SkillEstimateHistory.at.desc())
    ).all()
    return [
        SkillHistoryOut(
            id=historique.id,
            at=historique.at,
            skill_code=skill.code,
            skill_label=skill.label,
            previous_level=historique.previous_level,
            new_level=historique.new_level,
            cause=historique.cause.value,
            confidence=historique.confidence,
        )
        for historique, skill in lignes
    ]
