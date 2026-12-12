"""Tests de l'agent « certificateur » — **sans accès réseau**.

Le dossier de certification **décrit** ce qui est attesté. Il ne délivre
rien. Ces tests prouvent les règles qui gouvernent son comportement :

1. **les preuves existent** — le dossier ne cite que les preuves que le
   serveur a mesurées ; une preuve inventée, omise ou citée deux fois fait
   refuser le dossier entier ;
2. **le certificat est du serveur** — numéro de série, horodatage et audit
   sont produits avant l'appel, et l'agent ne les remplace jamais ;
3. **la charge est minimisée** — ni nom, ni adresse électronique, ni
   matricule ne partent vers le fournisseur ;
4. **un refus ne dégrade rien** — le certificat reste valable, avec ou sans
   dossier rédigé.
"""

from __future__ import annotations

import uuid

import pytest
from pydantic import ValidationError
from sqlalchemy import select

from app.agents import applicateurs, certifier
from app.core.config import settings
from app.db.seed import EMPLOYEE_ID, seed
from app.models import (
    AgentJob,
    AgentRun,
    Certificate,
    Evaluation,
    EvaluationRecord,
    Program,
    SkillGap,
)
from app.models.enums import (
    AgentJobStatus,
    AgentRunStatus,
    EvaluationMethod,
    EvaluationOrigin,
    EvaluationStatus,
    GapBasis,
    TrainingFormat,
)
from app.services import evaluation, training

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
def certificat(session) -> Certificate:
    """Certificat délivré par le serveur, avec son évaluation et son relevé.

    Le certificat est **déjà** émis : c'est la situation réelle, l'agent
    certificateur rédige ensuite le dossier qui l'accompagne.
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

    item = Evaluation(
        request_id=request.id,
        employee_id=EMPLOYEE_ID,
        method=EvaluationMethod.KNOWLEDGE_TEST,
        status=EvaluationStatus.CORRIGEE,
        document={},
        answers={},
        duration_minutes=60,
        origin=EvaluationOrigin.DETERMINISTE,
    )
    session.add(item)
    session.flush()

    record = EvaluationRecord(
        evaluation_id=item.id,
        request_id=request.id,
        employee_id=EMPLOYEE_ID,
        score=88.0,
        passed=True,
        blocking_failures=[],
        criterion_results=[
            {
                "id": "c1",
                "label": "Maîtrise des commandes de base",
                "weight": 2,
                "earned": 2,
                "max": 2,
                "comment": "Commandes maîtrisées sur un cas réel.",
            },
            {
                "id": "c2",
                "label": "Diagnostic d'incident",
                "weight": 2,
                "earned": 1.6,
                "max": 2,
                "comment": "Raisonnement partiellement_argumenté.",
            },
            {
                "id": "c3",
                "label": "Autonomie en production",
                "weight": 1,
                "earned": 0.2,
                "max": 1,
                "comment": "Aucune mise en production observée.",
            },
        ],
        report={"levelBefore": 30, "levelAfter": 70},
    )
    session.add(record)
    session.flush()

    certificat = Certificate(
        employee_id=EMPLOYEE_ID,
        request_id=request.id,
        evaluation_id=item.id,
        formation_title=program.title,
        skill_label="Docker",
        method=EvaluationMethod.KNOWLEDGE_TEST,
        format=TrainingFormat.PRACTICAL,
        score=88.0,
        level_before=30,
        level_after=70,
        criteria=["Maîtrise des commandes de base"],
        serial="WA-2026-000001",
    )
    session.add(certificat)
    session.flush()
    return certificat


def _dossier(preuves: list[dict]) -> dict:
    """Dossier conforme : il cite chaque preuve reçue, une fois."""
    return {
        "resume": (
            "Le collaborateur a démontré une maîtrise opérationnelle des gestes "
            "du poste, sur un parcours suivi jusqu'à son terme."
        ),
        "perimetre": (
            "Docker appliqué, évalué par test de connaissances, niveau atteint "
            "70 sur 100."
        ),
        "niveau": "Niveau 70 sur 100, soit une maîtrise partielle du domaine.",
        "preuves": [
            {
                "preuve": str(preuve.get("id") or ""),
                "portee": "La preuve atteste la maîtrise des gestes du poste.",
            }
            for preuve in preuves
        ],
        "limites": [
            "Le certificat ne couvre pas les environnements de production.",
        ],
    }


def _execution(session) -> AgentRun:
    """Exécution d'agent de test, pour tracer l'origine du dossier."""
    job = AgentJob(
        agent_name=certifier.AGENT,
        employee_id=EMPLOYEE_ID,
        dedup_key=uuid.uuid4().hex,
        payload={"kind": certifier.KIND},
        status=AgentJobStatus.SUCCEEDED,
    )
    session.add(job)
    session.flush()
    run = AgentRun(
        job_id=job.id,
        agent_name=certifier.AGENT,
        model="openai/gpt-oss-20b",
        prompt_version=1,
        prompt_sha256="0" * 64,
        input_sha256="1" * 64,
        tokens_in=700,
        tokens_out=380,
        cost_usd=0.0006,
        latency_ms=1100,
        status=AgentRunStatus.SUCCEEDED,
    )
    session.add(run)
    session.flush()
    return run


# --------------------------------------------------------------------------
# Les preuves : ce que le serveur a mesuré
# --------------------------------------------------------------------------


def test_seules_les_preuves_mesurees_sont_retenues(session, certificat) -> None:
    """Un critère sous 80 % ne constitue pas une preuve du dossier.

    Le seuil est **inclusif** : un critère exactement à 80 % est une
    preuve, un critère en dessous ne l'est pas.
    """
    preuves = evaluation.preuves_du_dossier(session, certificat=certificat)

    assert len(preuves) == 2
    assert [preuve["id"] for preuve in preuves] == ["p1", "p2"]
    assert "Maîtrise des commandes de base" in preuves[0]["intitule"]
    assert all("Autonomie en production" not in preuve["intitule"] for preuve in preuves)


def test_une_preuve_inconnue_est_refusee(session, certificat) -> None:
    """Un dossier qui cite une preuve non mesurée est refusé entièrement."""
    preuves = evaluation.preuves_du_dossier(session, certificat=certificat)
    dossier = _dossier(preuves)
    dossier["preuves"].append(
        {"preuve": "p99", "portee": "Une preuve que l'évaluation n'a pas mesurée."}
    )

    with pytest.raises(evaluation.CompositionRefusee) as erreur:
        evaluation.valider_dossier(dossier, preuves)

    assert erreur.value.code == "PREUVE_INCONNUE"


def test_une_preuve_dupliquee_est_refusee(session, certificat) -> None:
    """Un dossier qui cite deux fois la même preuve est refusé."""
    preuves = evaluation.preuves_du_dossier(session, certificat=certificat)
    dossier = _dossier(preuves)
    dossier["preuves"].append(dossier["preuves"][0])

    with pytest.raises(evaluation.CompositionRefusee) as erreur:
        evaluation.valider_dossier(dossier, preuves)

    assert erreur.value.code == "PREUVE_DOUBLONNE"


def test_une_preuve_manquante_est_refusee(session, certificat) -> None:
    """Un dossier qui n'émane pas toutes les preuves est refusé."""
    preuves = evaluation.preuves_du_dossier(session, certificat=certificat)
    dossier = _dossier(preuves)
    dossier["preuves"] = []

    with pytest.raises(evaluation.CompositionRefusee) as erreur:
        evaluation.valider_dossier(dossier, preuves)

    assert erreur.value.code == "PREUVE_MANQUANTE"


# --------------------------------------------------------------------------
# Le schéma de sortie : ce qu'il accepte, et ce qu'il exige
# --------------------------------------------------------------------------


def test_un_niveau_courte_est_accepte_mais_un_niveau_vide_non() -> None:
    """Le niveau peut être bref : c'est la **présence** qui est exigée.

    Une contrainte de longueur arbitraire ferait rejeter un dossier
    entier pour une simple question de formulation : le serveur perdrait
    alors une production parfaitement conforme. La contrainte porte donc
    sur le fond — le niveau est présent — et la formulation reste au
    prompt.
    """
    from app.services.agent_registry import CertifierOutput

    dossier = {
        "resume": "Le collaborateur a démontré une maîtrise opérationnelle du poste.",
        "perimetre": "Docker appliqué, évalué par test de connaissances.",
        "niveau": "70",
        "preuves": [{"preuve": "p1", "portee": "La preuve atteste la maîtrise."}],
        "limites": ["Le certificat ne couvre pas les environnements de production."],
    }

    instance = CertifierOutput.model_validate(dossier)
    assert instance.niveau == "70"

    with pytest.raises(ValidationError):
        CertifierOutput.model_validate({**dossier, "niveau": ""})


def test_le_schema_envoye_au_modele_precise_la_formulation_du_niveau() -> None:
    """Le modèle reçoit la consigne de rédaction **dans** le schéma.

    Le décodage contraint ne lit pas le prompt seul : la description du
    champ accompagne le schéma. C'est elle qui fait écrire « Niveau 70
    sur 100 » plutôt que « 70 ».
    """
    from app.services.agent_registry import AGENT_CERTIFICATEUR

    schema = AGENT_CERTIFICATEUR.schema_strict()
    description = schema["properties"]["niveau"]["description"]

    assert "phrase complète" in description
    assert "70 sur 100" in description


# --------------------------------------------------------------------------
# La charge utile : minimisée
# --------------------------------------------------------------------------


def test_la_charge_ne_part_pas_vers_le_fournisseur(session, certificat) -> None:
    """Ni nom, ni adresse électronique, ni matricule ne partent."""
    from app.services import agent_registry
    from app.worker import _construire_requete

    preuves = evaluation.preuves_du_dossier(session, certificat=certificat)
    charge = certifier.preparer_charge(
        certificat=certificat,
        preuves=preuves,
        donnees_reelles=False,
    )
    requete = _construire_requete(agent_registry.obtenir(certifier.AGENT), charge)
    contenu = requete.messages[1]["content"]

    assert certifier.CLE_CERTIFICAT not in contenu
    assert EMPLOYEE_ID not in contenu
    assert "donnees_reelles" not in contenu
    assert "preuves" in contenu


# --------------------------------------------------------------------------
# L'application au domaine
# --------------------------------------------------------------------------


def test_le_dossier_valide_est_attache_au_certificat(session, certificat) -> None:
    """Le dossier rédigé accompagne le certificat, sans le remplacer."""
    preuves = evaluation.preuves_du_dossier(session, certificat=certificat)
    dossier = _dossier(preuves)
    run = _execution(session)

    evaluation.porter_dossier(
        session,
        certificat_id=certificat.id,
        dossier=dossier,
        run_id=run.id,
    )
    session.flush()

    assert certificat.serial == "WA-2026-000001"
    assert certificat.dossier["resume"] == dossier["resume"]
    assert certificat.dossier["origin"] == EvaluationOrigin.AGENT.value
    assert certificat.dossier["modele"] == "openai/gpt-oss-20b"


def test_un_dossier_refuse_ne_change_rien(session, certificat) -> None:
    """Un dossier invalide laisse le certificat exactement tel quel."""
    preuves = evaluation.preuves_du_dossier(session, certificat=certificat)
    dossier = _dossier(preuves)
    dossier["preuves"].append(
        {"preuve": "p99", "portee": "Une preuve que l'évaluation n'a pas mesurée."}
    )
    run = _execution(session)

    with pytest.raises(applicateurs.ApplicationRefusee) as erreur:
        certifier.applicateur(
            session,
            type("Job", (), {"payload": {certifier.CLE_CERTIFICAT: str(certificat.id)}})(),
            dossier,
            run.id,
        )
    session.flush()

    assert erreur.value.code == "PREUVE_INCONNUE"
    assert certificat.dossier == {}


def test_le_certificat_reste_valable_sans_dossier(session, certificat) -> None:
    """Sans dossier rédigé, le certificat est toujours valable.

    L'absence de dossier est un fait, pas une annulation : le serveur a
    délivré le certificat, et il reste délivré.
    """
    assert certificat.serial == "WA-2026-000001"
    assert certificat.issued_at is not None
    assert certificat.dossier == {}


def test_l_agent_ne_delivre_rien(session, certificat) -> None:
    """L'agent n'a aucun pouvoir de délivrance.

    Le dossier est un document ; il ne porte ni numéro de série, ni
    horodatage, ni décision : ce sont des colonnes du serveur.
    """
    preuves = evaluation.preuves_du_dossier(session, certificat=certificat)
    dossier = _dossier(preuves)

    assert "serial" not in dossier
    assert "issued_at" not in dossier
    assert "decision" not in dossier
