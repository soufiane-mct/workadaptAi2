"""Une déclaration n'est jamais une évaluation (constat C6).

Avant ce lot, `est_evalue` se contentait de vérifier qu'une date
d'évaluation existait. Or une déclaration **pose** cette date : toute
compétence déclarée était donc comptée comme évaluée, et l'interface
annonçait un niveau vérifié là où il n'y avait qu'une parole.

Ces tests verrouillent la règle du serveur :

- seules les origines `ASSESSED` et `CERTIFIED` vérifient une maîtrise ;
- une déclaration expose son niveau (il est prudent et daté) mais n'est
  jamais comptée comme évaluée ;
- une observation issue d'une formation n'est pas non plus une évaluation ;
- l'exposition ne montre aucun niveau : son `0` est un placeholder.
"""

import uuid
from datetime import UTC, datetime

from sqlalchemy import select

from app.db.seed import EMPLOYEE_ID, seed
from app.models import Skill, SkillEstimate
from app.models.enums import SkillSource
from app.services import analysis

MOT_DE_PASSE = "Demo2026!"


def _estimation(source: SkillSource, level: int = 30) -> SkillEstimate:
    """Estimation en mémoire : ces règles ne consultent pas la base.

    La date d'évaluation est **toujours** posée : c'est bien elle qui
    faisait passer la déclaration pour une évaluation.
    """
    return SkillEstimate(
        employee_id=EMPLOYEE_ID,
        skill_id=uuid.uuid4(),
        level=level,
        target=80,
        confidence=0.5,
        trend=0,
        source=source,
        last_assessed_at=datetime.now(UTC),
    )


def test_seules_les_origines_verifiees_sont_evaluees() -> None:
    """`ASSESSED` et `CERTIFIED` seulement."""
    assert analysis.est_evalue(_estimation(SkillSource.ASSESSED)) is True
    assert analysis.est_evalue(_estimation(SkillSource.CERTIFIED)) is True


def test_une_declaration_n_est_jamais_comptee_comme_evaluee() -> None:
    """Le constat C6 : une déclaration porte une date, pas une preuve."""
    estimation = _estimation(SkillSource.DECLARED)

    # La date d'évaluation est bien posée : c'est bien elle qui faisait
    # passer la déclaration pour une évaluation.
    assert estimation.last_assessed_at is not None
    assert analysis.est_evalue(estimation) is False


def test_une_observation_n_est_jamais_comptee_comme_evaluee() -> None:
    """Une formation suivie n'a jamais vérifié une maîtrise."""
    estimation = _estimation(SkillSource.OBSERVED)

    assert estimation.last_assessed_at is not None
    assert analysis.est_evalue(estimation) is False


def test_une_exposition_n_est_jamais_comptee_comme_evaluee() -> None:
    """Une exposition ne dit rien de la maîtrise."""
    estimation = _estimation(SkillSource.EXPOSITION, level=0)

    assert analysis.est_evalue(estimation) is False


def test_une_declaration_affiche_son_niveau_mais_pas_comme_verifie() -> None:
    """Le niveau prudent reste affiché : c'est l'estimation, pas la preuve."""
    estimation = _estimation(SkillSource.DECLARED, level=analysis.NIVEAU_DECLARE)

    assert analysis.niveau_affiche(estimation) == analysis.NIVEAU_DECLARE
    assert analysis.est_evalue(estimation) is False


def test_une_exposition_n_expose_aucun_niveau() -> None:
    """Le `0` technique d'une exposition n'est jamais un niveau."""
    estimation = _estimation(SkillSource.EXPOSITION, level=0)

    assert analysis.niveau_affiche(estimation) is None


def test_une_evaluation_expose_un_niveau_verifie() -> None:
    """Une épreuve expose un niveau vérifié, avec son niveau et son statut."""
    estimation = _estimation(SkillSource.ASSESSED, level=75)

    assert analysis.niveau_affiche(estimation) == 75
    assert analysis.est_evalue(estimation) is True


def test_la_declaration_pose_une_estimation_non_evaluee(session) -> None:
    """Fin de parcours de l'analyse : `declarer` ne crée pas d'évaluation."""
    seed(session, MOT_DE_PASSE)

    analysis.declarer(session, "emp-test-c6", ["Docker"])
    session.commit()

    skill = session.scalar(select(Skill).where(Skill.code == "docker"))
    estimation = session.scalar(
        select(SkillEstimate).where(
            SkillEstimate.employee_id == "emp-test-c6",
            SkillEstimate.skill_id == skill.id,
        )
    )
    assert estimation is not None
    assert estimation.source == SkillSource.DECLARED
    assert estimation.last_assessed_at is not None
    assert analysis.est_evalue(estimation) is False
