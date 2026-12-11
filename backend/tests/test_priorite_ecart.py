"""La priorité d'un écart suit son déficit courant (constat C7).

Avant ce lot, `gap.priority` était écrite **une seule fois**, à la création
de l'écart. Après une évaluation réussie ou une formation terminée, le
déficit réel avait changé — et la priorité affichée restait celle du
départ. Le collaborateur lisait « priorité haute » sur un écart réduit à
quelques points.

Ces tests verrouillent la règle du serveur :

- la priorité est une valeur **dérivée** du déficit courant ;
- elle est recalculée et **datée** à chaque progression ;
- le recalcul ne touche ni au niveau, ni à la cible, ni aux preuves.
"""

from datetime import UTC, datetime

from sqlalchemy import select

from app.db.seed import EMPLOYEE_ID, seed
from app.models import Skill, SkillEstimate, SkillGap
from app.models.enums import GapBasis, GapPriority, SkillSource
from app.services import analysis

MOT_DE_PASSE = "Demo2026!"


def _ecart(session, code: str = "docker") -> SkillGap:
    """Écart du collaborateur de démonstration pour une compétence."""
    skill = session.scalar(select(Skill).where(Skill.code == code))
    assert skill is not None
    ecart = session.scalar(
        select(SkillGap).where(
            SkillGap.employee_id == EMPLOYEE_ID,
            SkillGap.skill_id == skill.id,
        )
    )
    assert ecart is not None
    return ecart


def test_la_priorite_suit_le_deficit_courant(session) -> None:
    """La priorité est calculée, pas saisie."""
    seed(session, MOT_DE_PASSE)
    ecart = _ecart(session)

    ecart.current_level = 20
    ecart.target_level = 80
    analysis.recalculer_priorite(ecart)

    assert ecart.priority == GapPriority.HIGH


def test_le_seuil_de_priorite_medium_est_respecte(session) -> None:
    """Un déficit de 20 points reste une priorité moyenne."""
    seed(session, MOT_DE_PASSE)
    ecart = _ecart(session)

    ecart.current_level = 60
    ecart.target_level = 80
    analysis.recalculer_priorite(ecart)

    assert ecart.priority == GapPriority.MEDIUM


def test_un_ecart_resolu_redescend_en_priorite_basse(session) -> None:
    """Un déficit de moins de 15 points n'est plus une priorité haute."""
    seed(session, MOT_DE_PASSE)
    ecart = _ecart(session)

    ecart.current_level = 70
    ecart.target_level = 80
    analysis.recalculer_priorite(ecart)

    assert ecart.priority == GapPriority.LOW


def test_le_recalcul_est_date(session) -> None:
    """La date du recalcul est conservée : la lecture dit *quand*."""
    seed(session, MOT_DE_PASSE)
    ecart = _ecart(session)

    avant = ecart.priority_updated_at
    ecart.current_level = 75
    analysis.recalculer_priorite(ecart)
    session.flush()
    session.refresh(ecart)

    assert ecart.priority_updated_at >= avant


def test_le_recalcul_prend_en_charge_une_date_explicite(session) -> None:
    """Un recalcul peut être daté à la source (événement daté)."""
    seed(session, MOT_DE_PASSE)
    ecart = _ecart(session)

    moment = datetime(2026, 1, 15, 10, 30, tzinfo=UTC)
    analysis.recalculer_priorite(ecart, instant=moment)

    assert ecart.priority_updated_at == moment


def test_le_recalcul_ne_touche_pas_au_niveau_ni_a_la_cible(session) -> None:
    """La priorité est dérivée : elle ne réécrit que son propre champ."""
    seed(session, MOT_DE_PASSE)
    ecart = _ecart(session)

    ecart.current_level = 55
    ecart.target_level = 80
    avant_sources = list(ecart.sources or [])
    avant_formats = list(ecart.recommended_formats or [])
    analysis.recalculer_priorite(ecart)

    assert ecart.current_level == 55
    assert ecart.target_level == 80
    assert list(ecart.sources or []) == avant_sources
    assert list(ecart.recommended_formats or []) == avant_formats


def test_une_exposition_garde_une_priorite_basse(session) -> None:
    """Une exposition n'a pas de déficit : sa priorité reste basse."""
    seed(session, MOT_DE_PASSE)
    ecart = _ecart(session)

    ecart.basis = analysis.GapBasis.EXPOSITION
    ecart.current_level = 0
    ecart.target_level = 80
    analysis.recalculer_priorite(ecart)

    assert ecart.priority == GapPriority.LOW


def test_la_priorite_est_recalculee_apres_une_evaluation(session) -> None:
    """Une évaluation qui progresse fait baisser la priorité de l'écart."""
    seed(session, MOT_DE_PASSE)
    ecart = _ecart(session)
    ecart.current_level = 45
    ecart.target_level = 80
    analysis.recalculer_priorite(ecart)
    session.commit()
    assert ecart.priority == GapPriority.HIGH

    from app.services import evaluation

    skill = session.get(Skill, ecart.skill_id)
    assert skill is not None
    evaluation._progression_niveau(
        session,
        employee_id=EMPLOYEE_ID,
        skill=skill,
        gap=ecart,
        niveau=75,
        reussi=True,
        event_id="evenement-test",
    )
    session.flush()
    session.refresh(ecart)

    assert ecart.current_level == 75
    assert ecart.priority == GapPriority.LOW


def test_la_priorite_d_un_ecart_declaree_est_deduite_du_deficit(session) -> None:
    """Un écart créé par une déclaration porte la bonne priorité d'emblée."""
    seed(session, MOT_DE_PASSE)

    analysis.declarer(session, "emp-test-priorite", ["Docker"])
    session.commit()

    skill = session.scalar(select(Skill).where(Skill.code == "docker"))
    ecart = session.scalar(
        select(SkillGap).where(
            SkillGap.employee_id == "emp-test-priorite",
            SkillGap.skill_id == skill.id,
        )
    )
    assert ecart is not None
    attendu = analysis.priorite_de(ecart.target_level - ecart.current_level)
    assert ecart.priority == attendu
    assert ecart.priority_updated_at is not None


def test_l_api_expose_la_date_du_recalcul(session) -> None:
    """L'API renvoie la priorité et sa date de recalcul."""
    from fastapi.testclient import TestClient

    from app.main import app

    client = TestClient(app)
    seed(session, MOT_DE_PASSE)

    reponse = client.post(
        "/api/v1/auth/login",
        json={"email": "soufiane.mechta@workadapt.demo", "password": MOT_DE_PASSE},
    )
    assert reponse.status_code == 200, reponse.text
    entetes = {"Authorization": f"Bearer {reponse.json()['access_token']}"}

    corps = client.get("/api/v1/profil/ecarts", headers=entetes)
    assert corps.status_code == 200, corps.text
    ecarts = corps.json()
    assert ecarts
    for ecart in ecarts:
        assert ecart["priority"] in ("HIGH", "MEDIUM", "LOW")
        assert ecart["priority_updated_at"] is not None


def test_l_estimation_source_reste_inchangee_par_le_recalcul(session) -> None:
    """Le recalcul de priorité ne reclass jamais l'origine du niveau."""
    seed(session, MOT_DE_PASSE)
    ecart = _ecart(session)
    skill = session.get(Skill, ecart.skill_id)
    assert skill is not None

    estimation = session.scalar(
        select(SkillEstimate).where(
            SkillEstimate.employee_id == EMPLOYEE_ID,
            SkillEstimate.skill_id == skill.id,
        )
    )
    assert estimation is not None
    avant = estimation.source

    analysis.recalculer_priorite(ecart)

    assert estimation.source == avant
    assert estimation.source in tuple(SkillSource)


def test_un_ecart_declare_n_est_pas_un_ecart_evalue(session) -> None:
    """Un écart `VERIFIED` issu d'une déclaration n'est pas « évalué ».

    La base `VERIFIED` signifie seulement que l'écart n'est pas une
    simple exposition. Le niveau courant, lui, n'a jamais été vérifié par
    une épreuve : l'API doit donc dire `evaluated = false`.
    """
    seed(session, MOT_DE_PASSE)

    analysis.declarer(session, "emp-test-evalue-ecart", ["Docker"])
    session.commit()

    from app.services.skills import ecarts_du_collaborateur

    ecarts = ecarts_du_collaborateur(session, "emp-test-evalue-ecart")

    assert len(ecarts) == 1
    ecart = ecarts[0]
    assert ecart.basis == GapBasis.VERIFIED
    assert ecart.evaluated is False


def test_un_ecart_issu_d_une_evaluation_est_evalue(session) -> None:
    """Après une épreuve, l'écart expose bien un niveau évalué."""
    seed(session, MOT_DE_PASSE)

    from app.services.skills import ecarts_du_collaborateur

    skill = session.scalar(select(Skill).where(Skill.code == "docker"))
    estimation = session.scalar(
        select(SkillEstimate).where(
            SkillEstimate.employee_id == EMPLOYEE_ID,
            SkillEstimate.skill_id == skill.id,
        )
    )
    assert estimation is not None
    estimation.source = SkillSource.CERTIFIED
    session.commit()

    ecarts = ecarts_du_collaborateur(session, EMPLOYEE_ID)
    docker = next(ecart for ecart in ecarts if ecart.skill_code == "docker")

    assert docker.evaluated is True


def test_les_competences_evaluees_passent_en_tete(session) -> None:
    """Le tri de l'API met en tête ce qui repose sur une épreuve.

    Une compétence déclarée n'est pas **filtrée** : elle reste visible,
    avec sa source. Seule l'ordre change.
    """
    seed(session, MOT_DE_PASSE)

    from app.services.skills import competences_du_collaborateur

    estimation = session.scalar(
        select(SkillEstimate).where(
            SkillEstimate.employee_id == EMPLOYEE_ID,
            SkillEstimate.skill_id == session.scalar(
                select(Skill.id).where(Skill.code == "docker")
            ),
        )
    )
    assert estimation is not None
    estimation.source = SkillSource.CERTIFIED
    session.commit()

    competences = competences_du_collaborateur(session, EMPLOYEE_ID)

    codes = [competence.code for competence in competences]
    assert len(codes) == len(set(codes)), "aucune compétence ne doit être dupliquée"
    assert "docker" in codes
    # La compétence certifiée est en tête, les autres restent présentes.
    assert competences[0].code == "docker"
    assert len(competences) >= 2


def test_le_tri_est_deterministe(session) -> None:
    """Deux appels rendent la même liste : le serveur est l'autorité."""
    seed(session, MOT_DE_PASSE)

    from app.services.skills import competences_du_collaborateur

    premier = [c.code for c in competences_du_collaborateur(session, EMPLOYEE_ID)]
    second = [c.code for c in competences_du_collaborateur(session, EMPLOYEE_ID)]

    assert premier == second
