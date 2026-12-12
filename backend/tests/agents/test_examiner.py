"""Tests de l'agent « évaluateur » — **sans accès réseau**.

L'agent évaluateur compose le **contenu libre** d'une épreuve : la mise en
situation de chaque question ouverte et son corrigé. Ces tests prouvent les
règles qui gouvernent son comportement :

1. **le barème reste au serveur** — l'agent ne voit ni options, ni clé de
   correction, ni points, ni thèmes attendus, et il ne peut pas les
   modifier ;
2. **rien n'est inventé** — il ne compose que les items que le serveur lui a
   proposés ; un item inconnu, dupliqué ou manquant fait refuser la
   composition entière ;
3. **la correction reste déterministe** — à réponses identiques, la note est
   identique, que l'épreuve ait été composée ou non ;
4. **un refus ne dégrade rien** — l'épreuve déterministe reste exactement
   ce qu'elle était, et le repli est explicite.
"""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select

from app.agents import examiner
from app.core.config import settings
from app.db.seed import EMPLOYEE_ID, seed
from app.models import AgentJob, AgentRun, Evaluation, Program, SkillGap
from app.models.enums import (
    AgentJobStatus,
    AgentRunStatus,
    EvaluationMethod,
    EvaluationOrigin,
    EvaluationStatus,
    GapBasis,
    TrainingFormat,
)
from app.services import evaluation, examination, training
from app.services.evaluation_content import build_evaluation_document

#: Mot de passe du compte de démonstration de la graine.
#:
#: Il vient de la **configuration**, et non d'une constante écrite ici : le
#: test ne doit pas réintroduire dans Git une valeur de mot de passe.
MOT_DE_PASSE = settings.seed_password


def _ecart_actionnable(session) -> SkillGap:
    """Écart du collaborateur de démonstration qui justifie une formation."""
    ecarts = session.scalars(
        select(SkillGap).where(SkillGap.employee_id == EMPLOYEE_ID)
    ).all()
    actionnables = [ecart for ecart in ecarts if ecart.basis != GapBasis.EXPOSITION]
    assert actionnables, "la graine doit produire au moins un écart actionnable"
    return actionnables[0]


@pytest.fixture
def epreuve(session) -> Evaluation:
    """Épreuve « en préparation », avec le document du serveur.

    Le document est celui que le serveur construit : il porte déjà le
    barème, et l'agent n'en verra qu'une partie.
    """
    seed(session, MOT_DE_PASSE)
    ecart = _ecart_actionnable(session)
    request = training.demander_formation(
        session,
        employee_id=EMPLOYEE_ID,
        gap_id=ecart.id,
        format=TrainingFormat.PRACTICAL,
        justification="Combler l'écart sur les gestes du poste.",
        commit=False,
    )
    session.flush()
    program = session.scalar(select(Program).where(Program.request_id == request.id))
    assert program is not None
    contenu = dict(program.content)
    contenu.setdefault("format", program.format.value)
    contenu.setdefault("completion", dict(program.completion))
    item = Evaluation(
        request_id=request.id,
        employee_id=EMPLOYEE_ID,
        method=EvaluationMethod.KNOWLEDGE_TEST,
        status=EvaluationStatus.GENERATION,
        document=build_evaluation_document(contenu, EvaluationMethod.KNOWLEDGE_TEST),
        answers={},
        duration_minutes=60,
        origin=EvaluationOrigin.DETERMINISTE,
    )
    session.add(item)
    session.flush()
    return item


def _composition(catalogue: list[examination.ItemExamen]) -> dict:
    """Composition conforme : un item, une situation, un corrigé."""
    return {
        "items": [
            {
                "element": item.id,
                "situation": (
                    "Vous reprenez un service en production après une mise en "
                    "production ratée, et l'équipe attend un diagnostic."
                ),
                "reponse_attendue": (
                    "La réponse distingue les faits observés, le mécanisme en "
                    "jeu et la décision prise, avec les commandes exécutées."
                ),
                "justification": (
                    "Une réponse maîtrisée s'appuie sur des faits vérifiables et "
                    "explicite le mécanisme avant de conclure."
                ),
            }
            for item in catalogue
        ]
    }


def _execution(session) -> AgentRun:
    """Exécution d'agent de test, pour tracer l'origine de l'épreuve."""
    job = AgentJob(
        agent_name=examiner.AGENT,
        employee_id=EMPLOYEE_ID,
        dedup_key=uuid.uuid4().hex,
        payload={"kind": examiner.KIND},
        status=AgentJobStatus.SUCCEEDED,
    )
    session.add(job)
    session.flush()
    run = AgentRun(
        job_id=job.id,
        agent_name=examiner.AGENT,
        model="openai/gpt-oss-20b",
        prompt_version=1,
        prompt_sha256="0" * 64,
        input_sha256="1" * 64,
        tokens_in=900,
        tokens_out=520,
        cost_usd=0.0009,
        latency_ms=1600,
        status=AgentRunStatus.SUCCEEDED,
    )
    session.add(run)
    session.flush()
    return run


# --------------------------------------------------------------------------
# Le catalogue : ce que l'agent voit, et ce qu'il ne voit pas
# --------------------------------------------------------------------------


def test_le_catalogue_ne_contient_que_des_questions_ouvertes(epreuve) -> None:
    """Une question fermée n'est jamais proposée à l'agent.

    Rédiger le contexte d'une question fermée reviendrait, trop souvent, à
    nommer la bonne réponse avant la passation.
    """
    catalogue = examination.catalogue_composable(dict(epreuve.document))

    assert catalogue, "l'épreuve doit comporter des questions ouvertes"
    assert all(item.genre != examination.GENRE_CHOIX for item in catalogue)
    assert len(catalogue) < len(examination.items_du_document(dict(epreuve.document)))


def test_la_charge_transmise_ne_porte_aucun_element_de_bareme(session, epreuve) -> None:
    """L'agent ne voit ni option, ni clé, ni point, ni thème attendu."""
    document = dict(epreuve.document)
    catalogue = examination.catalogue_composable(document)
    charge = examiner.preparer_charge(
        evaluation=epreuve,
        programme={"skillLabel": "Docker", "subject": "Docker appliqué"},
        items=catalogue,
        donnees_reelles=False,
    )

    interdits = (
        "correctIndexes",
        "options",
        "explanation",
        "expectedThemes",
        "points",
        "critical",
        "blocking",
        "successCriteria",
        "blockingCriteria",
        "mandatory",
        "redFlags",
    )
    for element in charge["items"]:
        for interdit in interdits:
            assert interdit not in element, f"{interdit} ne doit pas partir"


def test_la_charge_ne_part_pas_vers_le_fournisseur(session, epreuve) -> None:
    """Ni le matricule, ni la demande, ni le marqueur de gouvernance ne partent."""
    from app.services import agent_registry
    from app.worker import _construire_requete

    catalogue = examination.catalogue_composable(dict(epreuve.document))
    charge = examiner.preparer_charge(
        evaluation=epreuve,
        programme={"skillLabel": "Docker", "subject": "Docker appliqué"},
        items=catalogue,
        donnees_reelles=False,
    )
    requete = _construire_requete(agent_registry.obtenir(examiner.AGENT), charge)
    contenu = requete.messages[1]["content"]

    assert examiner.CLE_EVALUATION not in contenu
    assert EMPLOYEE_ID not in contenu
    assert "donnees_reelles" not in contenu
    assert "items" in contenu


# --------------------------------------------------------------------------
# Les invariants du domaine
# --------------------------------------------------------------------------


def test_un_item_inconnu_est_refuse(session, epreuve) -> None:
    """Une composition qui cite un item inexistant est refusée entièrement."""
    catalogue = examination.catalogue_composable(dict(epreuve.document))
    composition = _composition(catalogue)
    composition["items"][0]["element"] = "questions.999"

    with pytest.raises(examination.ExamenInvalide) as erreur:
        examination.valider_composition(composition, catalogue)

    assert erreur.value.code == "ELEMENT_INCONNU"


def test_un_item_duplique_est_refuse(session, epreuve) -> None:
    """Un item cité deux fois est refusé."""
    catalogue = examination.catalogue_composable(dict(epreuve.document))
    composition = _composition(catalogue)
    composition["items"][1]["element"] = composition["items"][0]["element"]

    with pytest.raises(examination.ExamenInvalide) as erreur:
        examination.valider_composition(composition, catalogue)

    assert erreur.value.code == "ELEMENT_DOUBLONE"


def test_un_item_manquant_est_refuse(session, epreuve) -> None:
    """Une composition incomplète est refusée."""
    catalogue = examination.catalogue_composable(dict(epreuve.document))
    composition = _composition(catalogue)
    composition["items"] = composition["items"][:-1]

    with pytest.raises(examination.ExamenInvalide) as erreur:
        examination.valider_composition(composition, catalogue)

    assert erreur.value.code == "ELEMENT_MANQUANT"


def test_une_situation_manquante_est_refusee(session, epreuve) -> None:
    """Une question sans mise en situation n'est pas composée."""
    catalogue = examination.catalogue_composable(dict(epreuve.document))
    composition = _composition(catalogue)
    composition["items"][0]["situation"] = "  "

    with pytest.raises(examination.ExamenInvalide) as erreur:
        examination.valider_composition(composition, catalogue)

    assert erreur.value.code == "SITUATION_MANQUANTE"


def test_un_corrige_manquant_est_refuse(session, epreuve) -> None:
    """Une question sans corrigé n'est pas composée."""
    catalogue = examination.catalogue_composable(dict(epreuve.document))
    composition = _composition(catalogue)
    composition["items"][0]["reponse_attendue"] = ""

    with pytest.raises(examination.ExamenInvalide) as erreur:
        examination.valider_composition(composition, catalogue)

    assert erreur.value.code == "REPONSE_MANQUANTE"


# --------------------------------------------------------------------------
# L'assemblage : le barème du serveur survit à la composition
# --------------------------------------------------------------------------


def test_l_assemblage_preserve_integralement_le_bareme(session, epreuve) -> None:
    """Le barème du serveur est repris tel quel, champ par champ."""
    document = dict(epreuve.document)
    catalogue = examination.catalogue_composable(document)
    composition = _composition(catalogue)

    nouveau = examination.assembler_document(
        document,
        composition["items"],
        origine=EvaluationOrigin.AGENT.value,
        modele="openai/gpt-oss-20b",
    )

    def _bareme(source: dict) -> list:
        lus: list = []
        for section in source.get("sections", []):
            for question in section.get("questions", []):
                lus.append(
                    {
                        "id": question.get("id"),
                        "correctIndexes": question.get("correctIndexes"),
                        "explanation": question.get("explanation"),
                        "points": question.get("points"),
                        "critical": question.get("critical"),
                    }
                )
        return lus

    assert _bareme(nouveau) == _bareme(document)
    assert nouveau["origin"] == EvaluationOrigin.AGENT.value


def test_la_composition_ajoute_la_situation_et_le_corrige(session, epreuve) -> None:
    """Chaque question ouverte composée porte sa situation et son corrigé."""
    document = dict(epreuve.document)
    catalogue = examination.catalogue_composable(document)
    composition = _composition(catalogue)

    nouveau = examination.assembler_document(
        document,
        composition["items"],
        origine=EvaluationOrigin.AGENT.value,
    )

    composes = [
        question
        for section in nouveau.get("sections", [])
        for question in section.get("questions", [])
        if question.get("situation")
    ]
    assert len(composes) == len(catalogue)
    for question in composes:
        assert question["situation"]
        assert question["corrige"]["reponseAttendue"]
        assert question["corrige"]["justification"]


def test_le_corrige_ne_quitte_pas_le_serveur_avant_la_correction(epreuve) -> None:
    """La copie publique de l'épreuve ne porte aucun corrigé."""
    from app.api.v1.evaluation import _sans_bareme

    document = dict(epreuve.document)
    catalogue = examination.catalogue_composable(document)
    composition = _composition(catalogue)
    nouveau = examination.assembler_document(
        document,
        composition["items"],
        origine=EvaluationOrigin.AGENT.value,
    )

    public = _sans_bareme(nouveau)
    for section in public.get("sections", []):
        for question in section.get("questions", []):
            assert "corrige" not in question
            assert "correctIndexes" not in question
            assert "explanation" not in question


# --------------------------------------------------------------------------
# L'application au domaine
# --------------------------------------------------------------------------


def test_la_composition_valide_porte_l_epreuve_au_statut_prete(session, epreuve) -> None:
    """Une composition valide remplace le contenu et trace son origine."""
    document = dict(epreuve.document)
    catalogue = examination.catalogue_composable(document)
    composition = _composition(catalogue)
    run = _execution(session)

    evaluation.appliquer_composition(
        session,
        evaluation_id=epreuve.id,
        composition=composition,
        run_id=run.id,
    )
    session.flush()

    assert epreuve.status == EvaluationStatus.PRETE
    assert epreuve.origin == EvaluationOrigin.AGENT
    assert epreuve.generator_run_id == run.id
    assert epreuve.document["origin"] == EvaluationOrigin.AGENT.value


def test_une_composition_refusee_ne_change_rien(session, epreuve) -> None:
    """Une composition invalide laisse l'épreuve exactement telle quelle."""
    document = dict(epreuve.document)
    avant = dict(epreuve.document)
    catalogue = examination.catalogue_composable(document)
    composition = _composition(catalogue)
    composition["items"][0]["element"] = "questions.999"
    run = _execution(session)

    with pytest.raises(examination.ExamenInvalide):
        evaluation.appliquer_composition(
            session,
            evaluation_id=epreuve.id,
            composition=composition,
            run_id=run.id,
        )

    assert epreuve.document == avant
    assert epreuve.origin == EvaluationOrigin.DETERMINISTE
    assert epreuve.status == EvaluationStatus.GENERATION


def test_une_epreuve_deja_commencee_ne_se_modifie_plus(session, epreuve) -> None:
    """Une épreuve commencée n'est plus recomposable."""
    document = dict(epreuve.document)
    catalogue = examination.catalogue_composable(document)
    composition = _composition(catalogue)
    run = _execution(session)
    epreuve.status = EvaluationStatus.EN_COURS
    session.flush()

    with pytest.raises(evaluation.CompositionRefusee) as erreur:
        evaluation.appliquer_composition(
            session,
            evaluation_id=epreuve.id,
            composition=composition,
            run_id=run.id,
        )

    assert erreur.value.code == "EPREUVE_COMMENCEE"


def test_l_incident_sert_l_epreuve_des_regles_du_serveur(session, epreuve) -> None:
    """Quand l'agent ne produit rien, l'épreuve est servie quand même.

    Le repli est **explicite** : l'origine reste celle des règles du
    serveur, et le collaborateur en est informé.
    """
    evaluation.preparer_evaluation_deterministe(
        session, evaluation_id=epreuve.id, motif="QUOTA_DEPASSE"
    )
    session.flush()

    assert epreuve.status == EvaluationStatus.PRETE
    assert epreuve.origin == EvaluationOrigin.DETERMINISTE
    assert "origin" not in epreuve.document


# --------------------------------------------------------------------------
# La correction : déterministe, et insensible à la composition
# --------------------------------------------------------------------------


def test_la_correction_ne_depend_pas_de_la_composition(session, epreuve) -> None:
    """À réponses identiques, la note est identique.

    C'est la garantie centrale : l'agent compose le contenu, mais il ne
    touche pas au barème, donc il ne peut pas déplacer la note.
    """
    document = dict(epreuve.document)
    catalogue = examination.catalogue_composable(document)
    composition = _composition(catalogue)
    run = _execution(session)

    reponses = {
        "kt-q1": [0],
        "kt-q2": [1],
        "kt-q3": [0, 1, 3],
        "kt-q4": [0],
        "kt-q5": (
            "J’ai appliqué la pratique sur un cas réel, collecté les faits, "
            "puis justifié la décision et le résultat obtenu."
        ),
    }
    avant = evaluation.correct(EvaluationMethod.KNOWLEDGE_TEST, document, reponses)
    evaluation.appliquer_composition(
        session,
        evaluation_id=epreuve.id,
        composition=composition,
        run_id=run.id,
    )
    session.flush()
    apres = evaluation.correct(
        EvaluationMethod.KNOWLEDGE_TEST, dict(epreuve.document), reponses
    )

    assert avant == apres
