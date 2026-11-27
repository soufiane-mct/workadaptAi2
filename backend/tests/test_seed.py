"""Le jeu de démonstration doit rester identique à celui du frontend."""

from sqlalchemy import func, select

from app.db.seed import EMPLOYEE_ID, seed
from app.models import (
    Consent,
    EmployeeProfile,
    Evidence,
    KpiSnapshot,
    Skill,
    SkillEstimate,
    SkillGap,
    User,
)
from app.models.enums import GapPriority, Role


def test_seed_cree_les_quatre_comptes(session) -> None:
    seed(session, "Demo2026!")

    utilisateurs = session.scalars(select(User)).all()
    roles = {utilisateur.role for utilisateur in utilisateurs}

    assert len(utilisateurs) == 4
    assert roles == {Role.EMPLOYEE, Role.MANAGER, Role.RH, Role.ADMIN}
    assert (
        session.scalar(select(func.count()).select_from(User).where(User.role == Role.EMPLOYEE))
        == 1
    )


def test_seed_cree_le_profil_et_les_consentements(session) -> None:
    seed(session, "Demo2026!")

    profil = session.scalar(select(EmployeeProfile))
    consentement = session.scalar(select(Consent))

    assert profil is not None
    assert profil.employee_id == EMPLOYEE_ID
    assert profil.first_name == "Soufiane"
    assert consentement is not None
    assert consentement.collect is True
    assert consentement.share_with_supervisor is True


def test_seed_cree_six_competences_et_six_ecarts(session) -> None:
    seed(session, "Demo2026!")

    assert session.scalar(select(func.count()).select_from(Skill)) == 6
    assert session.scalar(select(func.count()).select_from(SkillEstimate)) == 6
    assert session.scalar(select(func.count()).select_from(SkillGap)) == 6
    assert session.scalar(select(func.count()).select_from(Evidence)) == 6


def test_ecart_calcule_et_priorite_coherente(session) -> None:
    seed(session, "Demo2026!")

    ecarts = session.scalars(select(SkillGap)).all()
    docker = next(ecart for ecart in ecarts if ecart.gap == 35)

    assert docker.priority == GapPriority.HIGH
    assert docker.current_level == 45
    assert docker.target_level == 80


def test_photo_des_treize_kpi(session) -> None:
    seed(session, "Demo2026!")

    photo = session.scalar(select(KpiSnapshot))

    assert photo is not None
    assert len(photo.payload) == 13
    assert {entree["code"] for entree in photo.payload} >= {
        "COLLECT_COVERAGE",
        "EVAL_SUCCESS",
        "API_LATENCY",
    }


def test_seed_est_idempotent(session) -> None:
    seed(session, "Demo2026!")
    seed(session, "Demo2026!")

    assert session.scalar(select(func.count()).select_from(User)) == 4
    assert session.scalar(select(func.count()).select_from(SkillGap)) == 6
