"""Lecture des compétences et des écarts d'un collaborateur.

Seules les données du collaborateur connecté sont exposées : le filtrage par
propriétaire est fait en SQL, jamais dans le frontend.
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Evidence, Skill, SkillEstimate, SkillGap
from app.schemas.skills import GapOut, ObservedFactOut, SkillOut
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


def ecarts_du_collaborateur(session: Session, employee_id: str) -> list[GapOut]:
    """Écarts actionnables du collaborateur, du plus large au plus étroit.

    Les faits observés qui fondent chaque écart sont relus et rendus avec
    lui : l'interface affiche l'inférence **à côté** des faits datés, pour
    qu'une déduction ne soit jamais prise pour une preuve.
    """
    lignes = session.execute(
        select(SkillGap, Skill)
        .join(Skill, Skill.id == SkillGap.skill_id)
        .where(SkillGap.employee_id == employee_id)
        .order_by(SkillGap.gap.desc())
    ).all()

    ecarts: list[GapOut] = []
    for ecart, skill in lignes:
        faits = session.scalars(
            select(Evidence)
            .where(Evidence.gap_id == ecart.id)
            .order_by(Evidence.observed_at.desc())
        ).all()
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
                confidence=ecart.confidence,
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
