"""Tests de l'agent « relecteur » — **sans accès réseau**.

Le relecteur **relit** les réponses libres et rend un retour **qualitatif**.
Il ne note rien : le score, le seuil et la décision appartiennent au
serveur, qui les a calculés **avant** l'appel. Ces tests prouvent les règles
qui gouvernent son comportement :

1. **rien n'est inventé** — l'agent ne relit que les items que le serveur
   lui a proposés, et chaque citation doit se retrouver **mot pour mot**
   dans la réponse ;
2. **la note reste au serveur** — le verdict du relecteur n'entre dans aucun
   calcul de score, de seuil ou de décision ;
3. **un refus ne dégrade rien** — une relecture refusée laisse le rapport
   exactement tel que le serveur l'a écrit ;
4. **la charge est minimisée** — ni nom, ni adresse électronique, ni
   matricule ne partent vers le fournisseur.
"""

from __future__ import annotations

import json

import pytest
from sqlalchemy import select

from app.agents import relecteur
from app.core.config import settings
from app.db.seed import EMPLOYEE_ID, seed
from app.models import AgentJob, Consent, Evaluation, EvaluationRecord, SkillGap
from app.models.enums import (
    EvaluationMethod,
    EvaluationOrigin,
    EvaluationStatus,
    GapBasis,
    TrainingFormat,
)
from app.services import agent_registry, evaluation, training
from app.worker import _construire_requete

MOT_DE_PASSE = settings.seed_password

#: Document d'épreuve minimal : deux questions fermées, une question libre.
DOCUMENT = {
    "method": EvaluationMethod.KNOWLEDGE_TEST.value,
    "sections": [
        {
            "id": "sec-1",
            "title": "Section 1",
            "questions": [
                {
                    "id": "kt-q1",
                    "type": "QCM",
                    "prompt": "Question fermée.",
                    "options": ["a", "b"],
                    "correctIndexes": [0],
                    "explanation": "Notion clé : conteneur.",
                    "points": 1,
                },
                {
                    "id": "kt-q2",
                    "type": "TECHNICAL",
                    "prompt": "Expliquez la gestion du cache.",
                    "explanation": "Attendu : invalidation du cache par couche.",
                    "points": 3,
                },
            ],
        }
    ],
    "questions": [
        {
            "id": "ca-q1",
            "prompt": "Quels faits retenez-vous ?",
            "expectedThemes": ["faits observés", "hypothèses"],
            "points": 15,
        }
    ],
}

#: Réponses remises : une question fermée, une question libre.
ANSWERS = {
    "kt-q1": [0],
    "kt-q2": (
        "Le cache est invalide couche par couche : une modification du "
        "Dockerfile invalide les étapes suivantes, et le build repart de là."
    ),
    "ca-q1": (
        "Les faits observés sont les logs du conteneur et la latence mesurée. "
        "Les hypothèses restent à confirmer avec l'équipe d'exploitation."
    ),
}

ITEMS = [
    {
        "id": "kt-q2",
        "question": "Expliquez la gestion du cache.",
        "attendu": ["Attendu : invalidation du cache par couche."],
        "reponse": ANSWERS["kt-q2"],
    },
    {
        "id": "ca-q1",
        "question": "Quels faits retenez-vous ?",
        "attendu": ["faits observés", "hypothèses"],
        "reponse": ANSWERS["ca-q1"],
    },
]


def _relecture(item: str = "kt-q2", **champs) -> dict:
    """Relecture conforme : un item, une citation verbatim."""
    contenu = {
        "item": item,
        "verdict": "SOLIDE",
        "resume": (
            "La réponse explique l'invalidation du cache couche par couche et "
            "nomme le point de redémarrage du build."
        ),
        "points_forts": ["L'invalidation par couche est expliquée."],
        "points_a_ameliorer": [],
        "citations": [
            {
                "extrait": (
                    "Le cache est invalide couche par couche : une modification "
                    "du Dockerfile invalide les étapes suivantes"
                )
            }
        ],
    }
    contenu.update(champs)
    return {"items": [contenu]}


@pytest.fixture
def epreuve(session) -> Evaluation:
    """Épreuve corrigée, avec son rapport de correction."""
    seed(session, MOT_DE_PASSE)
    ecarts = session.scalars(
        select(SkillGap).where(SkillGap.employee_id == EMPLOYEE_ID)
    ).all()
    actionnables = [ecart for ecart in ecarts if ecart.basis != GapBasis.EXPOSITION]
    assert actionnables, "la graine doit produire au moins un écart actionnable"
    request = training.demander_formation(
        session,
        employee_id=EMPLOYEE_ID,
        gap_id=actionnables[0].id,
        format=TrainingFormat.PRACTICAL,
        justification="Combler l'écart sur les gestes du poste.",
        commit=False,
    )
    session.flush()

    item = Evaluation(
        request_id=request.id,
        employee_id=EMPLOYEE_ID,
        method=EvaluationMethod.KNOWLEDGE_TEST,
        status=EvaluationStatus.CORRIGEE,
        document=DOCUMENT,
        answers=dict(ANSWERS),
        duration_minutes=60,
        origin=EvaluationOrigin.DETERMINISTE,
    )
    session.add(item)
    session.flush()
    record = EvaluationRecord(
        evaluation_id=item.id,
        request_id=request.id,
        employee_id=EMPLOYEE_ID,
        score=82.0,
        passed=True,
        blocking_failures=[],
        criterion_results=[],
        report={"score": 82, "passScore": 75, "decision": "REUSSI"},
    )
    session.add(record)
    session.commit()
    session.refresh(item)
    return item


# --------------------------------------------------------------------------
# Le contrat de l'agent
# --------------------------------------------------------------------------


def test_l_agent_est_declare_avec_un_schema_strict() -> None:
    """L'agent est déclaré : prompt, version, schéma."""
    agent = agent_registry.obtenir(relecteur.AGENT)
    assert agent.version == 1
    assert agent.fichier_prompt == "relecteur_v1.md"
    assert len(agent.empreinte_prompt()) == 64

    schema = agent.schema_sortie.model_json_schema()
    assert "items" in schema["properties"]
    # Le schéma ne contient aucun champ de décision : l'agent ne note pas.
    for interdit in ("niveau", "level", "note", "score", "maitrise", "reussi"):
        assert interdit not in schema["properties"]


def test_l_agent_est_ancre_sur_les_items_du_serveur() -> None:
    """La politique d'ancrage désigne les items du catalogue de relecture."""
    agent = agent_registry.obtenir(relecteur.AGENT)
    assert agent.politique_citations == "ITEM"


def test_les_listes_de_relecture_sont_des_tableaux_non_nullables() -> None:
    """`points_forts`, `points_a_ameliorer` et `citations` sont toujours des tableaux."""
    agent = agent_registry.obtenir(relecteur.AGENT)
    item = agent.schema_strict()["$defs"]["RelectureItem"]["properties"]

    for nom in ("points_forts", "points_a_ameliorer", "citations"):
        assert item[nom].get("type") == "array", nom
        assert "anyOf" not in item[nom], nom


def test_le_verdict_est_une_appreciation_et_non_une_note() -> None:
    """Le verdict est une lecture qualitative, parmi trois valeurs."""
    schema = agent_registry.obtenir(relecteur.AGENT).schema_sortie
    item = schema.model_json_schema()["$defs"]["RelectureItem"]
    assert item["properties"]["verdict"]["enum"] == ["SOLIDE", "PARTIEL", "INSUFFISANT"]


# --------------------------------------------------------------------------
# Les items : ce qui peut être relu
# --------------------------------------------------------------------------


def test_seules_les_reponses_libres_sont_relues() -> None:
    """Une question à choix n'a rien à relire."""
    items = evaluation.items_libres(DOCUMENT, ANSWERS)

    assert [item["id"] for item in items] == ["kt-q2", "ca-q1"]
    assert all(item["reponse"] for item in items)


def test_une_reponse_vide_ne_produit_pas_d_item() -> None:
    """Une question sans réponse n'est pas relue."""
    items = evaluation.items_libres(DOCUMENT, {**ANSWERS, "kt-q2": "   "})

    assert [item["id"] for item in items] == ["ca-q1"]


def test_les_items_ne_portent_pas_de_barème() -> None:
    """L'agent ne voit ni points, ni seuil, ni clé de correction."""
    items = evaluation.items_libres(DOCUMENT, ANSWERS)

    for item in items:
        assert set(item) == {"id", "question", "attendu", "reponse"}


# --------------------------------------------------------------------------
# La validation : rien n'est inventé
# --------------------------------------------------------------------------


def test_une_relecture_conforme_est_acceptee() -> None:
    """Une relecture qui couvre tout et cite verbatim est validée."""
    relus = evaluation.valider_relecture(_relecture(), ITEMS[:1])

    assert len(relus) == 1
    assert relus[0]["item"] == "kt-q2"


def test_un_item_inconnu_est_refuse() -> None:
    """L'agent ne peut pas relire un item que le serveur n'a pas proposé."""
    with pytest.raises(evaluation.CompositionRefusee) as erreur:
        evaluation.valider_relecture(_relecture("kt-q99"), ITEMS[:1])

    assert erreur.value.code == "ITEM_INCONNU"


def test_un_item_duplique_est_refuse() -> None:
    """Un item relu deux fois fait refuser la relecture entière."""
    relecture = _relecture()
    relecture["items"].append(dict(relecture["items"][0]))

    with pytest.raises(evaluation.CompositionRefusee) as erreur:
        evaluation.valider_relecture(relecture, ITEMS[:1])

    assert erreur.value.code == "ITEM_DOUBLONNE"


def test_un_item_manquant_est_refuse() -> None:
    """Une relecture qui ne couvre pas tout le catalogue est refusée."""
    with pytest.raises(evaluation.CompositionRefusee) as erreur:
        evaluation.valider_relecture(_relecture(), ITEMS)

    assert erreur.value.code == "ITEM_MANQUANT"


def test_une_citation_absente_de_la_reponse_est_refusee() -> None:
    """Une citation reformulée est une citation fausse : elle est refusée."""
    relecture = _relecture()
    relecture["items"][0]["citations"] = [
        {"extrait": "Le cache se reconstruit intégralement à chaque build."}
    ]

    with pytest.raises(evaluation.CompositionRefusee) as erreur:
        evaluation.valider_relecture(relecture, ITEMS[:1])

    assert erreur.value.code == "CITATION_INCONNUE"


def test_une_citation_vide_est_refusee() -> None:
    """Une citation vide n'est pas une citation."""
    relecture = _relecture()
    relecture["items"][0]["citations"] = [{"extrait": "  "}]

    with pytest.raises(evaluation.CompositionRefusee) as erreur:
        evaluation.valider_relecture(relecture, ITEMS[:1])

    assert erreur.value.code == "CITATION_VIDE"


def test_une_relecture_vide_est_refusee() -> None:
    """Une relecture sans item n'est pas une relecture."""
    with pytest.raises(evaluation.CompositionRefusee) as erreur:
        evaluation.valider_relecture({"items": []}, ITEMS[:1])

    assert erreur.value.code == "RELECTURE_VIDE"


# --------------------------------------------------------------------------
# L'écriture : la note reste celle du serveur
# --------------------------------------------------------------------------


def test_la_relecture_est_ajoutee_au_rapport_sans_toucher_la_note(
    session, epreuve
) -> None:
    """La relecture s'ajoute au rapport : elle ne le remplace pas."""
    record = session.scalar(
        select(EvaluationRecord).where(EvaluationRecord.evaluation_id == epreuve.id)
    )
    assert record is not None
    score = record.score

    evaluation.porter_relecture(
        session,
        evaluation_id=epreuve.id,
        relecture=evaluation.valider_relecture(_relecture(), ITEMS[:1]),
        run_id=None,
    )
    session.flush()

    assert record.score == score
    assert record.report["decision"] == "REUSSI"
    relecture = record.report["relecture"]
    assert relecture["origin"] == EvaluationOrigin.AGENT.value
    assert relecture["items"][0]["item"] == "kt-q2"


def test_un_refus_laisse_le_rapport_intact(session, epreuve) -> None:
    """Une relecture refusée ne modifie pas le rapport du serveur."""
    record = session.scalar(
        select(EvaluationRecord).where(EvaluationRecord.evaluation_id == epreuve.id)
    )
    assert record is not None
    avant = dict(record.report)

    with pytest.raises(evaluation.CompositionRefusee):
        evaluation.valider_relecture(_relecture("kt-q99"), ITEMS[:1])

    assert dict(record.report) == avant


# --------------------------------------------------------------------------
# La charge utile : minimisée
# --------------------------------------------------------------------------


def test_la_charge_utile_ne_porte_pas_d_identite(session, epreuve) -> None:
    """Ni nom, ni adresse, ni matricule ne partent vers le fournisseur."""
    charge = relecteur.preparer_charge(
        evaluation=epreuve,
        items=ITEMS,
        donnees_reelles=False,
    )
    requete = _construire_requete(agent_registry.obtenir(relecteur.AGENT), charge)
    corps = json.loads(requete.messages[1]["content"])
    texte = json.dumps(corps, ensure_ascii=False).lower()

    assert EMPLOYEE_ID not in texte
    assert "soufiane" not in texte
    assert "@workadapt" not in texte
    # L'identifiant privé de l'épreuve ne part pas non plus.
    assert relecteur.CLE_EVALUATION not in corps
    assert corps["items"][0]["id"] == "kt-q2"


def test_le_travail_est_depose_avec_son_identifiant(session, epreuve) -> None:
    """Le travail porte l'épreuve visée, dans une clé privée."""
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
    session.commit()

    job = evaluation.demander_relecture(session, item=epreuve, answers=ANSWERS)

    assert job is not None
    assert job.agent_name == relecteur.AGENT
    assert job.payload[relecteur.CLE_EVALUATION] == str(epreuve.id)


def test_sans_consentement_aucun_travail_n_est_depose(session, epreuve) -> None:
    """Sans accord du collaborateur, rien ne part."""
    consent = session.scalar(
        select(Consent).where(Consent.employee_id == EMPLOYEE_ID)
    )
    if consent is not None:
        consent.ai_transfer = False
        session.commit()

    job = evaluation.demander_relecture(session, item=epreuve, answers=ANSWERS)

    assert job is None
    assert (
        session.scalar(
            select(AgentJob).where(AgentJob.agent_name == relecteur.AGENT)
        )
        is None
    )


def test_sans_reponse_libre_aucun_travail_n_est_depose(session, epreuve) -> None:
    """Une épreuve sans réponse libre n'a rien à relire."""
    job = evaluation.demander_relecture(
        session, item=epreuve, answers={"kt-q1": [0]}
    )

    assert job is None
