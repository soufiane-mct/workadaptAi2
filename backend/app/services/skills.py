"""Lecture des compétences et des écarts d'un collaborateur.

Seules les données du collaborateur connecté sont exposées : le filtrage par
propriétaire est fait en SQL, jamais dans le frontend.
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Evidence, Skill, SkillEstimate, SkillGap
from app.models.enums import SkillSource
from app.schemas.skills import GapOut, ObservedFactOut, SkillOut, TeamSkillOut
from app.services import analysis


def competences_du_collaborateur(session: Session, employee_id: str) -> list[SkillOut]:
    """Compétences suivies et niveau estimé du collaborateur.

    Une compétence qui n'a pas été évaluée n'a pas de niveau : l'API renvoie
    alors `level = None` et `evaluated = False`, pour que l'interface affiche
    « Niveau non évalué » plutôt que le 0 technique.
    """
    lignes = session.execute(
        select(Skill, SkillEstimate)
        .join(SkillEstimate, SkillEstimate.skill_id == Skill.id)
        .where(SkillEstimate.employee_id == employee_id)
        .order_by(Skill.label)
    ).all()

    return [
        SkillOut(
            code=skill.code,
            label=skill.label,
            category=skill.category,
            level=analysis.niveau_affiche(estimation),
            target=estimation.target,
            confidence=estimation.confidence,
            trend=estimation.trend,
            source=estimation.source,
            evaluated=analysis.est_evalue(estimation),
            last_assessed_at=estimation.last_assessed_at,
        )
        for skill, estimation in lignes
    ]


def competences_de_l_equipe(session: Session, employee_ids: list[str] | None) -> list[TeamSkillOut]:
    """Compétences suivies des membres d'une équipe.

    `employee_ids=None` signifie « périmètre global » : il est réservé à
    l'administrateur de la plateforme. Pour un encadrant, la liste est
    déjà restreinte à son équipe **et** aux collaborateurs qui partagent
    avec lui : ce service ne fait qu'appliquer ce filtre, il ne l'élargit
    jamais.

    Le contrat est celui du collaborateur : une compétence déclarée mais non
    évaluée est renvoyée avec `level = None` et `evaluated = False`.
    """
    requete = (
        select(SkillEstimate.employee_id, Skill, SkillEstimate)
        .join(Skill, Skill.id == SkillEstimate.skill_id)
        .order_by(SkillEstimate.employee_id, Skill.label)
    )
    if employee_ids is not None:
        if not employee_ids:
            return []
        requete = requete.where(SkillEstimate.employee_id.in_(employee_ids))

    return [
        TeamSkillOut(
            employee_id=employee_id,
            code=skill.code,
            label=skill.label,
            category=skill.category,
            level=analysis.niveau_affiche(estimation),
            target=estimation.target,
            confidence=estimation.confidence,
            trend=estimation.trend,
            source=estimation.source,
            evaluated=analysis.est_evalue(estimation),
            last_assessed_at=estimation.last_assessed_at,
        )
        for employee_id, skill, estimation in session.execute(requete).all()
    ]


def ecarts_du_collaborateur(session: Session, employee_id: str) -> list[GapOut]:
    """Écarts actionnables du collaborateur, du plus large au plus étroit.

    Les faits observés qui fondent chaque écart sont relus et rendus avec
    lui : l'interface affiche l'inférence **à côté** des faits datés, pour
    qu'une déduction ne soit jamais prise pour une preuve.

    La confiance affichée est celle de l'estimation **courante** : après une
    évaluation, le niveau repose sur l'épreuve (0,95) et non plus sur la
    seule déclaration (0,50). Afficher l'ancienne valeur ferait passer une
    maîtrise certifiée pour une simple déclaration.
    """
    lignes = session.execute(
        select(SkillGap, Skill)
        .join(Skill, Skill.id == SkillGap.skill_id)
        .where(SkillGap.employee_id == employee_id)
        .order_by(SkillGap.gap.desc())
    ).all()

    estimations = {
        estimation.skill_id: estimation
        for estimation in session.scalars(
            select(SkillEstimate).where(SkillEstimate.employee_id == employee_id)
        ).all()
    }

    ecarts: list[GapOut] = []
    for ecart, skill in lignes:
        faits = session.scalars(
            select(Evidence)
            .where(Evidence.gap_id == ecart.id)
            .order_by(Evidence.observed_at.desc())
        ).all()
        estimation = estimations.get(skill.id)
        confiance = ecart.confidence
        if estimation is not None and estimation.source in (
            SkillSource.ASSESSED,
            SkillSource.CERTIFIED,
        ):
            confiance = estimation.confidence
        ecarts.append(
            GapOut(
                id=ecart.id,
                skill_code=skill.code,
                skill_label=skill.label,
                current_level=ecart.current_level,
                target_level=ecart.target_level,
                gap=ecart.gap,
                basis=ecart.basis,
                priority=ecart.priority,
                confidence=confiance,
                inference=ecart.inference,
                sources=list(ecart.sources or []),
                recommended_formats=list(ecart.recommended_formats or []),
                observed_facts=[
                    ObservedFactOut(
                        id=fait.id,
                        at=fait.observed_at,
                        source=fait.source.value,
                        label=fait.label,
                        verified=fait.verified,
                        confidence=fait.weight,
                    )
                    for fait in faits
                ],
                status=ecart.status.value,
                detected_at=ecart.detected_at,
            )
        )
    return ecarts
