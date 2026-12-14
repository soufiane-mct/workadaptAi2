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


def _cle_de_tri(skill: Skill, estimation: SkillEstimate) -> tuple[int, int, str]:
    """Clé de tri des compétences, par source puis par déficit.

    L'ordre est **dérivé** et déterministe :

    1. les compétences **évaluées** d'abord — ce qui repose sur une épreuve
       est plus solide que ce qui repose sur une parole ;
    2. à l'intérieur d'un groupe, le plus grand déficit d'abord : c'est
       l'ordre d'action ;
    3. puis l'ordre alphabétique, pour que deux appels au serveur rendent
       toujours la même liste.

    Une compétence déclarée n'est **jamais filtrée** : elle reste visible,
    avec sa source. La masquer serait exactement le reproche fait à
    l'exposition — cacher une donnée au lieu de la qualifier.
    """
    deficit = max(0, estimation.target - estimation.level)
    return (0 if analysis.est_evalue(estimation) else 1, -deficit, skill.label)


def competences_du_collaborateur(session: Session, employee_id: str) -> list[SkillOut]:
    """Compétences suivies et niveau estimé du collaborateur.

    Une compétence qui n'a pas été évaluée n'a pas de niveau : l'API renvoie
    alors `level = None` et `evaluated = False`, pour que l'interface affiche
    « Niveau non évalué » plutôt que le 0 technique.

    Un niveau observé ou déclaré reste affiché : il porte simplement sa
    source, et `evaluated` dit qu'il n'a pas été vérifié par une épreuve.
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
        for skill, estimation in sorted(lignes, key=lambda ligne: _cle_de_tri(ligne[0], ligne[1]))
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

    Le tri est le même que pour le collaborateur : à l'intérieur du bloc d'un
    collaborateur, les compétences évaluées d'abord, puis par déficit
    décroissant, puis par ordre alphabétique. Les collaborateurs restent
    groupés : une décision d'encadrement se prend personne par personne.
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

    `evaluated` suit la même règle que les compétences : seul un niveau
    issu d'une épreuve (`ASSESSED` / `CERTIFIED`) est évalué. Un écart
    créé par une déclaration est `VERIFIED` — ce n'est pas une exposition —
    mais son niveau n'a jamais été vérifié, et l'interface doit le dire.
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
                # Le niveau courant de l'écart n'est évalué que s'il repose
                # sur une épreuve : la base de l'écart ne suffit pas.
                evaluated=estimation is not None and analysis.est_evalue(estimation),
                priority=ecart.priority,
                priority_updated_at=ecart.priority_updated_at,
                confidence=confiance,
                # Le texte servi est celui que le serveur compose : une
                # inférence d'agent est reprise telle quelle, une règle du
                # serveur porte toujours son marqueur. L'interface ne
                # décide jamais de la provenance.
                inference=analysis.inference_ecart(ecart, session=session),
                inference_origin=ecart.inference_origin,
                inference_model=ecart.inference_model,
                inference_at=ecart.inference_at,
                inference_sources=list(ecart.inference_sources or []),
                inference_market=list(ecart.inference_market or []),
                inference_divergence=(
                    dict(ecart.inference_divergence) if ecart.inference_divergence else None
                ),
                catalogue_version=ecart.catalogue_version,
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
