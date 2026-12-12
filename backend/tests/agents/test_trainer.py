"""Tests de l'agent « formateur » — **sans accès réseau**.

Le formateur ne réécrit pas un parcours : il **compose** un parcours à
partir d'un catalogue d'unités déjà rédigées par le serveur. Ces tests
prouvent les cinq règles qui gouvernent son comportement :

1. **rien n'est inventé** — l'agent ne peut citer qu'une ancre du
   catalogue, et une ancre inconnue fait rejeter le plan entier ;
2. **le serveur est seul juge** — durée, nombre d'unités, raison par
   unité, cohérence avec l'écart : le serveur tranche, pas le modèle ;
3. **le contenu d'évaluation reste au serveur** — le plan ne contient ni
   question, ni barème, ni critère de validation, ni seuil ;
4. **un plan refusé ne remplace rien** — le parcours déterministe reste
   exactement tel quel ;
5. **la rejouabilité** — à entrée identique, curriculum identique.
"""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select

from app.agents import trainer
from app.core.config import settings
from app.db.seed import EMPLOYEE_ID, seed
from app.models import AgentJob, AgentRun, Consent, Program, Skill, SkillGap
from app.models.enums import (
    AgentJobStatus,
    AgentRunStatus,
    Domain,
    GapBasis,
    ProgramOrigin,
    TrainingFormat,
)
from app.services import curriculum, training
from app.services.training import BuildContext, build_program, knowledge_for
from app.worker import _construire_requete

#: Mot de passe du compte de démonstration de la graine.
#:
#: Il vient de la **configuration**, et non d'une constante écrite ici : le
#: test ne doit pas réintroduire dans Git une valeur de mot de passe.
MOT_DE_PASSE = settings.seed_password


def _ecart_actionnable(session) -> SkillGap:
    """Écart du collaborateur de démonstration qui justifie un parcours."""
    ecarts = session.scalars(
        select(SkillGap).where(SkillGap.employee_id == EMPLOYEE_ID)
    ).all()
    actionnables = [
        ecart for ecart in ecarts if ecart.basis != GapBasis.EXPOSITION
    ]
    assert actionnables, "la graine doit produire au moins un écart actionnable"
    return actionnables[0]


@pytest.fixture
def parcours(session) -> tuple[BuildContext, dict]:
    """Parcours déterministe du collaborateur de démonstration.

    Il est construit par le **code du produit** : c'est le même chemin que
    celui de `demander_formation`, et le même contenu que celui que le
    collaborateur lit.
    """
    seed(session, MOT_DE_PASSE)
    ecart = _ecart_actionnable(session)
    competence = session.get(Skill, ecart.skill_id)
    assert competence is not None
    contexte = BuildContext(
        request_id=str(uuid.uuid4()),
        format=TrainingFormat.PRACTICAL,
        skill_code=competence.code,
        skill_label=competence.label,
        subject=training.SUBJETS.get(
            competence.code, f"{competence.label} appliqué au poste"
        ),
        domain=Domain.DEV,
        level_from=ecart.current_level,
        level_to=ecart.target_level,
        weekly_hours=training.HEURES_HEBDOMADAIRES,
    )
    pack = knowledge_for(
        competence.code,
        competence.label,
        contexte.subject,
        contexte.domain,
    )
    return contexte, build_program(contexte, pack)


def _plan_valide(
    ancres: list[curriculum.Ancre], minutes: int | None = None
) -> dict:
    """Plan conforme aux invariants : toutes les ancres, dans l'ordre."""
    return {
        "titre": "Parcours personnalisé",
        "resume": "Un parcours composé pour ce collaborateur et cet écart de niveau.",
        "objectifs": [
            "Maîtriser les gestes du quotidien",
            "Savoir expliquer les choix",
        ],
        "unites": [
            {
                "ancre": ancre.id,
                "titre": f"{ancre.titre} — appliqué au poste",
                "objectif": f"Être capable de réaliser {ancre.titre} sans aide.",
                "minutes": minutes if minutes is not None else ancre.minutes,
                "raison": (
                    "Cette unité correspond directement à l'écart de niveau "
                    "observé sur ce poste."
                ),
            }
            for ancre in ancres
        ],
    }


def _code_erreur(
    plan: dict,
    ancres: list[curriculum.Ancre],
    *,
    minutes_cible: int,
    unites_minimales: int,
    ecart_niveau: int,
) -> str:
    """Code d'erreur du refus, pour un plan invalide."""
    with pytest.raises(curriculum.CurriculumInvalide) as erreur:
        curriculum.valider_plan(
            plan,
            ancres,
            minutes_cible=minutes_cible,
            unites_minimales=unites_minimales,
            ecart_niveau=ecart_niveau,
        )
    return erreur.value.code


def test_le_catalogue_d_ancres_vient_du_parcours_du_serveur(parcours) -> None:
    """Les ancres sont les unités du parcours déterministe, pas autre chose."""
    _, programme = parcours
    ancres = curriculum.ancres_du_programme(programme)
    assert ancres, "le parcours doit porter des unités"
    unites = training.program_units(programme)
    assert len(ancres) == len(unites)
    for index, (ancre, unite) in enumerate(zip(ancres, unites, strict=True), start=1):
        assert ancre.id == f"u{index}"
        assert ancre.unite_id == unite["id"]
        assert ancre.minutes == unite["minutes"]
        assert ancre.titre == unite["title"]


def test_les_ancres_ne_portent_rien_du_barreme(parcours) -> None:
    """Le catalogue ne contient aucune réponse : c'est un plan, pas un barème."""
    _, programme = parcours
    for ancre in curriculum.ancres_du_programme(programme):
        assert "correct" not in ancre.titre.lower()
        assert not hasattr(ancre, "reponse")
        assert set(vars(ancre)) == {
            "id",
            "titre",
            "objectif",
            "notions",
            "unite_id",
            "minutes",
        }


def test_un_plan_vide_est_refuse(parcours) -> None:
    """Un plan sans unité ne remplace pas le parcours."""
    _, programme = parcours
    ancres = curriculum.ancres_du_programme(programme)
    plan = _plan_valide(ancres)
    plan["unites"] = []
    code = _code_erreur(
        plan,
        ancres,
        minutes_cible=curriculum.minutes_cible_du_programme(programme),
        unites_minimales=curriculum.UNITES_MINIMALES,
        ecart_niveau=0,
    )
    assert code == "PLAN_VIDE"


def test_une_ancre_inconnue_est_refusee(parcours) -> None:
    """Une ancre absente du catalogue fait rejeter le plan entier."""
    _, programme = parcours
    ancres = curriculum.ancres_du_programme(programme)
    plan = _plan_valide(ancres)
    plan["unites"][0]["ancre"] = "u999"
    code = _code_erreur(
        plan,
        ancres,
        minutes_cible=curriculum.minutes_cible_du_programme(programme),
        unites_minimales=curriculum.UNITES_MINIMALES,
        ecart_niveau=0,
    )
    assert code == "ANCRE_INCONNUE"


def test_une_ancre_repetee_est_refusee(parcours) -> None:
    """La même unité ne peut pas figurer deux fois dans le plan."""
    _, programme = parcours
    ancres = curriculum.ancres_du_programme(programme)
    plan = _plan_valide(ancres)
    plan["unites"][1]["ancre"] = plan["unites"][0]["ancre"]
    code = _code_erreur(
        plan,
        ancres,
        minutes_cible=curriculum.minutes_cible_du_programme(programme),
        unites_minimales=curriculum.UNITES_MINIMALES,
        ecart_niveau=0,
    )
    assert code == "ANCRE_DUPLIQUEE"


def test_une_raison_manquante_est_refusee(parcours) -> None:
    """Une unité sans raison n'est pas acceptée : c'est ce qui personalise."""
    _, programme = parcours
    ancres = curriculum.ancres_du_programme(programme)
    plan = _plan_valide(ancres)
    plan["unites"][0]["raison"] = "  "
    code = _code_erreur(
        plan,
        ancres,
        minutes_cible=curriculum.minutes_cible_du_programme(programme),
        unites_minimales=curriculum.UNITES_MINIMALES,
        ecart_niveau=0,
    )
    assert code == "RAISON_MANQUANTE"


def test_un_plan_qui_atteint_pas_la_duree_est_refuse(parcours) -> None:
    """Le curriculum ne peut pas être plus court que le filet de sécurité."""
    _, programme = parcours
    ancres = curriculum.ancres_du_programme(programme)
    minutes_cible = curriculum.minutes_cible_du_programme(programme)
    plan = _plan_valide(ancres, minutes=10)
    code = _code_erreur(
        plan,
        ancres,
        minutes_cible=minutes_cible,
        unites_minimales=curriculum.UNITES_MINIMALES,
        ecart_niveau=0,
    )
    assert code == "DUREE_INSUFFISANTE"


def test_un_plan_trop_court_en_unites_est_refuse(parcours) -> None:
    """Le plan doit porter assez d'unités pour être un parcours."""
    _, programme = parcours
    ancres = curriculum.ancres_du_programme(programme)
    minutes_cible = curriculum.minutes_cible_du_programme(programme)
    plan = _plan_valide(ancres)
    plan["unites"] = plan["unites"][:2]
    plan["unites"][0]["minutes"] = minutes_cible
    plan["unites"][1]["minutes"] = 10
    code = _code_erreur(
        plan,
        ancres,
        minutes_cible=minutes_cible,
        unites_minimales=curriculum.UNITES_MINIMALES,
        ecart_niveau=0,
    )
    assert code == "UNITES_INSUFFISANTES"


def test_un_plan_qui_ignore_l_ecart_de_niveau_est_refuse(parcours) -> None:
    """Le plan doit couvrir l'écart de niveau visé."""
    _, programme = parcours
    ancres = curriculum.ancres_du_programme(programme)
    minutes_cible = curriculum.minutes_cible_du_programme(programme)
    plan = _plan_valide(ancres)
    plan["unites"] = plan["unites"][1:]
    plan["unites"][0]["minutes"] = minutes_cible
    code = _code_erreur(
        plan,
        ancres,
        minutes_cible=minutes_cible,
        unites_minimales=1,
        ecart_niveau=100,
    )
    assert code == "COHERENCE_ECART"


def test_un_plan_trop_long_est_refuse(parcours) -> None:
    """Le plan ne peut pas contenir plus d'unités que le catalogue."""
    _, programme = parcours
    ancres = curriculum.ancres_du_programme(programme)
    minutes_cible = curriculum.minutes_cible_du_programme(programme)
    plan = _plan_valide(ancres)
    plan["unites"].append(dict(plan["unites"][0], ancre="u999"))
    code = _code_erreur(
        plan,
        ancres,
        minutes_cible=minutes_cible,
        unites_minimales=curriculum.UNITES_MINIMALES,
        ecart_niveau=0,
    )
    assert code == "TROP_D_UNITES"


def test_l_assemblage_preserve_les_contenus_du_serveur(parcours) -> None:
    """Les questions, les critères et le seuil restent ceux du serveur."""
    contexte, programme = parcours
    ancres = curriculum.ancres_du_programme(programme)
    plan = _plan_valide(ancres)
    minutes_cible = curriculum.minutes_cible_du_programme(programme)
    curriculum.valider_plan(
        plan,
        ancres,
        minutes_cible=minutes_cible,
        unites_minimales=curriculum.UNITES_MINIMALES,
        ecart_niveau=0,
    )
    nouveau = curriculum.assembler_programme(programme, plan, ancres, ctx=contexte)
    assert nouveau["completion"]["passScore"] == programme["completion"]["passScore"]
    assert (
        nouveau["completion"]["requireAllCheckpoints"]
        == programme["completion"]["requireAllCheckpoints"]
    )
    assert nouveau["completion"]["requireCapstone"] is True
    for avant, apres in zip(programme["labs"], nouveau["labs"], strict=True):
        assert apres["steps"] == avant["steps"]
        assert apres["successCriteria"] == avant["successCriteria"]
        assert apres["environment"] == avant["environment"]
        assert apres["reason"]
        assert apres["generatedBy"] == "agent"


def test_l_assemblage_recalcule_la_duree_et_le_plan_d_etude(parcours) -> None:
    """Durée totale, heures et plan d'étude sont recalculés par le serveur."""
    contexte, programme = parcours
    ancres = curriculum.ancres_du_programme(programme)
    plan = _plan_valide(ancres, minutes=90)
    minutes_cible = curriculum.minutes_cible_du_programme(programme)
    curriculum.valider_plan(
        plan,
        ancres,
        minutes_cible=minutes_cible,
        unites_minimales=curriculum.UNITES_MINIMALES,
        ecart_niveau=0,
    )
    nouveau = curriculum.assembler_programme(programme, plan, ancres, ctx=contexte)
    total = sum(unite["estimatedMinutes"] for unite in nouveau["labs"])
    assert total == 90 * len(nouveau["labs"])
    assert nouveau["estimatedHours"] == round(total / 60, 1)
    assert nouveau["completion"]["minMinutes"] == total
    assert nouveau["completion"]["requiredUnits"] == len(nouveau["labs"])
    assert len(nouveau["studyPlan"]) == nouveau["estimatedDays"]


def test_deux_profils_voisins_donnent_deux_curricula_differents(parcours) -> None:
    """Le curriculum dépend du profil : deux profils voisins, deux parcours."""
    contexte, programme = parcours
    ancres = curriculum.ancres_du_programme(programme)
    kwargs = {
        "minutes_cible": curriculum.minutes_cible_du_programme(programme),
        "unites_minimales": curriculum.UNITES_MINIMALES,
        "ecart_niveau": 0,
    }
    plan_a = _plan_valide(ancres)
    plan_a["titre"] = "Parcours — profil A"
    plan_a["unites"][0]["raison"] = (
        "Le profil A rencontre un écart sur l'outillage du quotidien : "
        "cette unité sert directement à ce geste."
    )
    plan_a["unites"][0]["objectif"] = "Maîtriser le geste quotidien du profil A."
    plan_b = _plan_valide(ancres)
    plan_b["titre"] = "Parcours — profil B"
    plan_b["unites"][0]["raison"] = (
        "Le profil B a déjà les gestes mais n'explique pas ses choix : "
        "cette unité travaille la justification."
    )
    plan_b["unites"][0]["objectif"] = "Expliquer ses choix devant un collègue."
    plan_b["unites"] = list(reversed(plan_b["unites"]))
    curriculum.valider_plan(plan_a, ancres, **kwargs)
    curriculum.valider_plan(plan_b, ancres, **kwargs)
    parcours_a = curriculum.assembler_programme(programme, plan_a, ancres, ctx=contexte)
    parcours_b = curriculum.assembler_programme(programme, plan_b, ancres, ctx=contexte)
    assert parcours_a["title"] != parcours_b["title"]
    assert parcours_a["labs"][0]["reason"] != parcours_b["labs"][0]["reason"]
    assert parcours_a["labs"][0]["reason"]
    assert parcours_b["labs"][0]["reason"]
    assert len(parcours_a["labs"]) == len(parcours_b["labs"])
    assert all(unite["steps"] for unite in parcours_a["labs"])


def test_a_entree_identique_le_curriculum_est_identique(parcours) -> None:
    """Rejouabilité : le même plan appliqué au même parcours donne le même résultat."""
    contexte, programme = parcours
    ancres = curriculum.ancres_du_programme(programme)
    plan = _plan_valide(ancres)
    curriculum.valider_plan(
        plan,
        ancres,
        minutes_cible=curriculum.minutes_cible_du_programme(programme),
        unites_minimales=curriculum.UNITES_MINIMALES,
        ecart_niveau=0,
    )
    premier = curriculum.assembler_programme(programme, plan, ancres, ctx=contexte)
    second = curriculum.assembler_programme(programme, plan, ancres, ctx=contexte)
    assert premier == second


def _demande_de_test() -> object:
    """Demande minimale, pour préparer une charge utile."""
    Demande = type(
        "Demande",
        (),
        {
            "id": uuid.UUID("11111111-2222-3333-4444-555555555555"),
            "format": TrainingFormat.PRACTICAL,
            "justification": "Combler l'écart sur les gestes du poste.",
        },
    )
    return Demande()


def _execution_de_test(session) -> AgentRun:
    """Exécution d'agent de test, pour tracer l'origine du parcours.

    Le parcours pointe vers une exécution **réelle** en base : c'est
    cette liaison qui permet de relire le modèle qui a composé le
    curriculum.
    """
    job = AgentJob(
        agent_name=trainer.AGENT,
        employee_id=EMPLOYEE_ID,
        dedup_key=uuid.uuid4().hex,
        payload={"kind": trainer.KIND},
        status=AgentJobStatus.SUCCEEDED,
    )
    session.add(job)
    session.flush()
    run = AgentRun(
        job_id=job.id,
        agent_name=trainer.AGENT,
        model="openai/gpt-oss-120b",
        prompt_version=1,
        prompt_sha256="0" * 64,
        input_sha256="1" * 64,
        tokens_in=1200,
        tokens_out=640,
        cost_usd=0.0012,
        latency_ms=1850,
        status=AgentRunStatus.SUCCEEDED,
    )
    session.add(run)
    session.flush()
    return run


def test_la_demande_ne_part_pas_vers_le_fournisseur(session, parcours) -> None:
    """La clé privée de la demande est retirée avant l'appel."""
    from app.services import agent_registry

    _, programme = parcours
    ancres = curriculum.ancres_du_programme(programme)
    charge = trainer.preparer_charge(
        demande=_demande_de_test(),
        programme=programme,
        ancres=ancres,
        minutes_cible=curriculum.minutes_cible_du_programme(programme),
        ecart_niveau=30,
    )
    requete = _construire_requete(agent_registry.obtenir("trainer"), charge)
    contenu = requete.messages[1]["content"]
    assert trainer.CLE_DEMANDE not in contenu
    assert "11111111-2222-3333-4444-555555555555" not in contenu
    assert EMPLOYEE_ID not in contenu
    assert "donnees_reelles" not in contenu
    assert "ancres" in contenu


def test_l_appel_du_formateur_est_rejouable(session, parcours) -> None:
    """La graine est dérivée de l'entrée : même entrée, même graine."""
    from app.services import agent_registry

    _, programme = parcours
    ancres = curriculum.ancres_du_programme(programme)
    agent = agent_registry.obtenir("trainer")

    def _charge() -> dict:
        return trainer.preparer_charge(
            demande=_demande_de_test(),
            programme=programme,
            ancres=ancres,
            minutes_cible=curriculum.minutes_cible_du_programme(programme),
            ecart_niveau=30,
        )

    premiere = _construire_requete(agent, _charge())
    seconde = _construire_requete(agent, _charge())
    assert premiere.seed is not None
    assert premiere.seed == seconde.seed
    assert premiere.temperature == 0.0


def test_un_plan_refuse_ne_remplace_pas_le_parcours(session, parcours) -> None:
    """Le parcours déterministe reste exactement tel quel après un refus."""
    seed(session, MOT_DE_PASSE)
    ecart = _ecart_actionnable(session)
    request = training.demander_formation(
        session,
        employee_id=EMPLOYEE_ID,
        gap_id=ecart.id,
        format=TrainingFormat.PRACTICAL,
        justification="Combler l'écart.",
        commit=False,
    )
    session.flush()
    programme_avant = session.scalar(
        select(Program).where(Program.request_id == request.id)
    )
    assert programme_avant is not None
    contenu_avant = dict(programme_avant.content)
    version_avant = programme_avant.version
    with pytest.raises(curriculum.CurriculumInvalide):
        training.appliquer_plan(
            session,
            request_id=request.id,
            plan={
                "titre": "Plan invalide",
                "resume": "Un plan qui ne tient pas les invariants du serveur.",
                "objectifs": ["Objectif"],
                "unites": [
                    {
                        "ancre": "u999",
                        "titre": "Unité inventée",
                        "objectif": "Objectif de l'unité inventée.",
                        "minutes": 30,
                        "raison": "Cette unité n'existe pas dans le catalogue.",
                    }
                ],
            },
            run_id=uuid.uuid4(),
        )
    assert programme_avant.content == contenu_avant
    assert programme_avant.version == version_avant
    assert programme_avant.origin == ProgramOrigin.DETERMINISTE


def test_un_plan_valide_remplace_le_parcours_et_trace_son_origine(
    session, parcours
) -> None:
    """Un plan valide remplace le parcours, et l'origine est tracée."""
    seed(session, MOT_DE_PASSE)
    ecart = _ecart_actionnable(session)
    request = training.demander_formation(
        session,
        employee_id=EMPLOYEE_ID,
        gap_id=ecart.id,
        format=TrainingFormat.PRACTICAL,
        justification="Combler l'écart.",
        commit=False,
    )
    session.flush()
    programme_avant = session.scalar(
        select(Program).where(Program.request_id == request.id)
    )
    assert programme_avant is not None
    ancres = curriculum.ancres_du_programme(dict(programme_avant.content))
    plan = _plan_valide(ancres)
    run = _execution_de_test(session)
    version_avant = programme_avant.version
    training.appliquer_plan(
        session,
        request_id=request.id,
        plan=plan,
        run_id=run.id,
    )
    session.flush()
    programme_apres = session.scalar(
        select(Program).where(Program.request_id == request.id)
    )
    assert programme_apres is not None
    assert programme_apres.origin == ProgramOrigin.AGENT
    assert programme_apres.generator_run_id == run.id
    assert programme_apres.version == version_avant + 1
    for unite in programme_apres.content["labs"]:
        assert unite["reason"]
    for unite in programme_apres.content["labs"]:
        assert unite["steps"]
        assert unite["successCriteria"]


def test_le_travail_du_formateur_est_depose_dans_la_file(session, parcours) -> None:
    """La régénération ne fait qu'échanger une demande et renvoyer un statut."""
    seed(session, MOT_DE_PASSE)
    ecart = _ecart_actionnable(session)
    request = training.demander_formation(
        session,
        employee_id=EMPLOYEE_ID,
        gap_id=ecart.id,
        format=TrainingFormat.PRACTICAL,
        justification="Combler l'écart.",
        commit=False,
    )
    session.flush()
    consentement = session.scalar(
        select(Consent).where(Consent.employee_id == EMPLOYEE_ID)
    )
    if consentement is None:
        session.add(
            Consent(
                employee_id=EMPLOYEE_ID,
                collect=True,
                share_with_supervisor=False,
                ai_transfer=True,
            )
        )
    else:
        consentement.ai_transfer = True
    session.flush()
    training.regenerer_programme(
        session,
        request_id=request.id,
        employee_id=EMPLOYEE_ID,
        donnees_reelles=False,
        commit=False,
    )
    session.flush()
    job = session.scalar(
        select(AgentJob).where(AgentJob.agent_name == trainer.AGENT)
    )
    assert job is not None
    assert job.status.value == "PENDING"
    assert job.payload[trainer.CLE_DEMANDE] == str(request.id)
    programme = session.scalar(
        select(Program).where(Program.request_id == request.id)
    )
    assert programme is not None
    assert programme.origin == ProgramOrigin.DETERMINISTE
