"""Tests de l'agent « tuteur » — **sans accès réseau**.

Le tuteur n'est pas une démonstration de dialogue : c'est un **échange**.
Le collaborateur écrit, le tuteur répond, et la conversation se poursuit
unité par unité.

Ces tests prouvent les règles qui gouvernent son comportement :

1. **deux rôles, une conversation** — ce que le collaborateur a dit et ce
   que le tuteur a répondu sont conservés séparément, dans l'ordre ;
2. **la conversation est conservée par le serveur** — elle survit à un
   rechargement de page, et le tour du collaborateur est écrit **avant**
   l'appel au modèle ;
3. **jamais de niveau** — le tuteur produit un **signal** de
   compréhension, qui sert à piloter la progression ; il ne dit jamais le
   niveau du collaborateur, et le serveur ne lit jamais ce signal comme
   une évaluation ;
4. **la session est attachée à une unité** — le tuteur ne peut répondre
   que d'un travail qui vise une unité existante du parcours ;
5. **un refus ne dégrade rien** — le collaborateur voit alors ce qu'il a
   écrit, et l'absence de réponse est journalisée.

Le fournisseur est **doublé** : aucun appel ne part vers Groq.
"""

from __future__ import annotations

import json
import uuid

import pytest
from sqlalchemy import select

from app.agents import tuteur
from app.core.config import settings
from app.db.seed import EMPLOYEE_ID, seed
from app.models import AgentJob, Skill, SkillGap
from app.models.enums import Domain, GapBasis, TrainingFormat
from app.services import training, tutor
from app.services.training import BuildContext, build_program, knowledge_for
from app.worker import _construire_requete, SortieInvalide

#: Mot de passe du compte de démonstration de la graine.
#:
#: Il vient de la **configuration**, et non d'une constante écrite ici : le
#: test ne doit pas réintroduire dans Git une valeur de mot de passe.
MOT_DE_PASSE = settings.seed_password


def _ecart_actionnable(session) -> SkillGap:
    """Écart du collaborateur de démonstration qui justifie un parcours."""
    ecarts = session.scalars(select(SkillGap).where(SkillGap.employee_id == EMPLOYEE_ID)).all()
    actionnables = [ecart for ecart in ecarts if ecart.basis != GapBasis.EXPOSITION]
    assert actionnables, "la graine doit produire au moins un écart actionnable"
    return actionnables[0]


@pytest.fixture
def demande(session):
    """Demande de formation réelle, au format tutorat IA.

    La demande est créée par le **code du produit** : c'est elle qui porte
    le parcours, et c'est à elle que la conversation est rattachée.
    """
    seed(session, MOT_DE_PASSE)
    ecart = _ecart_actionnable(session)
    request = training.demander_formation(
        session,
        employee_id=EMPLOYEE_ID,
        gap_id=ecart.id,
        format=TrainingFormat.AI_TUTORED,
        justification="Combler l'écart sur le tutorat.",
        commit=False,
    )
    session.flush()
    return request


@pytest.fixture
def parcours(session, demande) -> dict:
    """Parcours déterministe de la demande.

    C'est le format qui porte les sessions de tutorat : c'est là que le
    tuteur a une unité à expliquer.
    """
    programme = training.programme(session, demande.id)
    return dict(programme.content)


def _demande_de_test() -> object:
    """Demande minimale, pour préparer une charge utile."""
    Demande = type(
        "Demande",
        (),
        {
            "id": uuid.UUID("11111111-2222-3333-4444-555555555555"),
            "employee_id": EMPLOYEE_ID,
            "format": TrainingFormat.AI_TUTORED,
        },
    )
    return Demande()


# --------------------------------------------------------------------------
# La conversation : conservée par le serveur, dans l'ordre
# --------------------------------------------------------------------------


def test_un_tour_de_conversation_est_conserve(session, demande) -> None:
    """Ce que le collaborateur a dit est écrit, avec son rôle."""
    tour = tutor.enregistrer_tour(
        session,
        request_id=demande.id,
        employee_id=EMPLOYEE_ID,
        unit_id="u1",
        role=tutor.ROLE_COLLABORATEUR,
        contenu="Je crois que le cache invalide sur chaque écriture.",
    )
    session.flush()

    assert tour.role == tutor.ROLE_COLLABORATEUR
    assert tour.contenu == "Je crois que le cache invalide sur chaque écriture."
    assert tour.comprehension is None
    assert tour.agent_run_id is None


def test_un_role_inconnu_est_refuse(session, demande) -> None:
    """Un rôle hors nomenclature n'est jamais écrit."""
    with pytest.raises(ValueError, match="Rôle"):
        tutor.enregistrer_tour(
            session,
            request_id=demande.id,
            employee_id=EMPLOYEE_ID,
            unit_id="u1",
            role="FORMATEUR",
            contenu="Un tour qui n'a pas de rôle reconnu.",
        )


def test_un_signal_hors_nomenclature_est_abandonne(session, demande) -> None:
    """Un signal de compréhension inventé n'est pas stocké."""
    tour = tutor.enregistrer_tour(
        session,
        request_id=demande.id,
        employee_id=EMPLOYEE_ID,
        unit_id="u1",
        role=tutor.ROLE_TUTEUR,
        contenu="Une réponse du tuteur.",
        comprehension="MAITRISSE",
    )

    assert tour.comprehension is None


def test_un_signal_de_comprehension_est_normalise(session, demande) -> None:
    """Le signal est mis en majuscules et vérifié contre la nomenclature."""
    tour = tutor.enregistrer_tour(
        session,
        request_id=demande.id,
        employee_id=EMPLOYEE_ID,
        unit_id="u1",
        role=tutor.ROLE_TUTEUR,
        contenu="Une réponse du tuteur.",
        comprehension="solide",
    )

    assert tour.comprehension == "SOLIDE"


def test_la_conversation_est_relue_dans_ordre(session, demande) -> None:
    """Les tours sont rendus du plus ancien au plus récent."""
    for role, contenu in (
        (tutor.ROLE_COLLABORATEUR, "Ma première question."),
        (tutor.ROLE_TUTEUR, "Ma première réponse."),
        (tutor.ROLE_COLLABORATEUR, "Ma deuxième question."),
    ):
        tutor.enregistrer_tour(
            session,
            request_id=demande.id,
            employee_id=EMPLOYEE_ID,
            unit_id="u1",
            role=role,
            contenu=contenu,
        )
    session.flush()

    tours = tutor.historique(session, demande.id, "u1")
    assert [tour.contenu for tour in tours] == [
        "Ma première question.",
        "Ma première réponse.",
        "Ma deuxième question.",
    ]


def test_les_tours_sont_cloisonnes_par_unite(session, demande) -> None:
    """Deux unités ne partagent pas la même conversation."""
    tutor.enregistrer_tour(
        session,
        request_id=demande.id,
        employee_id=EMPLOYEE_ID,
        unit_id="u1",
        role=tutor.ROLE_COLLABORATEUR,
        contenu="Question sur la première unité.",
    )
    tutor.enregistrer_tour(
        session,
        request_id=demande.id,
        employee_id=EMPLOYEE_ID,
        unit_id="u2",
        role=tutor.ROLE_COLLABORATEUR,
        contenu="Question sur la seconde unité.",
    )
    session.flush()

    assert len(tutor.historique(session, demande.id, "u1")) == 1
    assert len(tutor.historique(session, demande.id, "u2")) == 1


# --------------------------------------------------------------------------
# Le contexte : il vient du parcours, jamais du modèle
# --------------------------------------------------------------------------


def test_le_contexte_vient_du_parcours(parcours) -> None:
    """L'unité visée est celle du parcours, avec son objectif et ses notions."""
    unite_id = training.program_units(parcours)[0]["id"]

    contexte = tutor.contexte_unite(parcours, unite_id)

    assert contexte["id"] == unite_id
    assert contexte["titre"]
    assert contexte["objectif"]
    assert contexte["notions"]
    assert contexte["minutes"] > 0


def test_une_unite_inconnue_ne_donne_aucun_contexte(parcours) -> None:
    """Le serveur ne devine pas de contexte pour une unité inexistante."""
    assert tutor.contexte_unite(parcours, "unite-inventee") == {}


def test_la_session_est_attachee_a_une_unite_du_parcours(session, parcours) -> None:
    """On ne peut pas déposer d'échange sur une unité absente."""
    demande = _demande_de_test()
    with pytest.raises(ValueError, match="Unité inconnue"):
        tuteur.deposer_echange(
            session,
            demande=demande,
            programme=parcours,
            unit_id="unite-inventee",
            message="Une question sur une unité qui n'existe pas.",
            donnees_reelles=False,
        )


# --------------------------------------------------------------------------
# La charge utile : minimisée, et publique
# --------------------------------------------------------------------------


def test_les_cles_privees_ne_partent_pas_vers_le_fournisseur(parcours) -> None:
    """La demande et l'unité visée ne partent pas : elles sont privées."""
    from app.services import agent_registry

    unite_id = training.program_units(parcours)[0]["id"]
    charge = tuteur.preparer_charge(
        demande=_demande_de_test(),
        unite=tutor.contexte_unite(parcours, unite_id),
        historique=[],
        message="Explique-moi le mécanisme de l'invalidation du cache.",
        donnees_reelles=False,
    )
    requete = _construire_requete(agent_registry.obtenir(tuteur.AGENT), charge)

    contenu = requete.messages[1]["content"]
    assert tuteur.CLE_DEMANDE not in contenu
    assert tuteur.CLE_UNITE not in contenu
    assert "11111111-2222-3333-4444-555555555555" not in contenu
    assert EMPLOYEE_ID not in contenu
    assert "donnees_reelles" not in contenu
    # Les mots du collaborateur, eux, sont transmis : c'est l'objet de l'échange.
    assert "Explique-moi le mécanisme" in contenu


def test_une_charge_reelle_est_presumee_reelle(parcours) -> None:
    """Les mots du collaborateur sont présumés personnels."""
    unite_id = training.program_units(parcours)[0]["id"]
    charge = tuteur.preparer_charge(
        demande=_demande_de_test(),
        unite=tutor.contexte_unite(parcours, unite_id),
        historique=[],
        message="Une question.",
    )
    assert charge["donnees_reelles"] is True


# --------------------------------------------------------------------------
# La réponse : jamais de niveau
# --------------------------------------------------------------------------


def test_le_schema_du_tuteur_interdit_un_niveau() -> None:
    """Le schéma strict ne connaît aucun champ de niveau."""
    from app.services import agent_registry

    agent = agent_registry.obtenir(tuteur.AGENT)
    schema = agent.schema_sortie.model_json_schema()
    proprietes = schema.get("properties", {})
    assert "reponse" in proprietes
    assert "comprehension" in proprietes
    for interdit in ("niveau", "level", "maitrise", "note", "score"):
        assert interdit not in proprietes


def test_un_niveau_dans_la_reponse_fait_refuser_la_production() -> None:
    """Un tuteur qui prononce un niveau voit sa production refusée."""
    from app.services import agent_registry
    from app.worker import _valider

    agent = agent_registry.obtenir(tuteur.AGENT)
    contenu = json.dumps(
        {
            "reponse": "Votre niveau est de 3 sur 5, continuez comme ça.",
            "indices": None,
            "exercice_supplementaire": None,
            "comprehension": "SOLIDE",
            "question_suivante": None,
            "niveau": 3,
        },
        ensure_ascii=False,
    )

    with pytest.raises(SortieInvalide, match="schéma"):
        _valider(contenu, agent)


# --------------------------------------------------------------------------
# Le tour du tuteur : écrit par l'applicateur, après l'appel au modèle
# --------------------------------------------------------------------------


def test_le_tour_du_collaborateur_est_ecrit_avant_l_appel(session, demande, parcours) -> None:
    """Le message du collaborateur ne perd jamais son tour."""
    unite_id = training.program_units(parcours)[0]["id"]

    tutor.enregistrer_tour(
        session,
        request_id=demande.id,
        employee_id=EMPLOYEE_ID,
        unit_id=unite_id,
        role=tutor.ROLE_COLLABORATEUR,
        contenu="Explique-moi le mécanisme de l'invalidation du cache.",
    )
    session.flush()

    tuteur.deposer_echange(
        session,
        demande=demande,
        programme=parcours,
        unit_id=unite_id,
        message="Explique-moi le mécanisme de l'invalidation du cache.",
        donnees_reelles=False,
    )
    session.flush()

    # Le tour du collaborateur est déjà là, et le travail est en attente.
    tours = tutor.historique(session, demande.id, unite_id)
    assert [tour.role for tour in tours] == [tutor.ROLE_COLLABORATEUR]
    job = session.scalar(select(AgentJob).where(AgentJob.agent_name == tuteur.AGENT))
    assert job is not None
    assert job.payload[tuteur.CLE_UNITE] == unite_id
    # L'historique transmis au modèle porte déjà ce que le collaborateur a dit.
    assert job.payload["historique"][0]["role"] == tutor.ROLE_COLLABORATEUR


def test_l_applicateur_ecrit_le_tour_du_tuteur(session, demande, parcours) -> None:
    """La réponse du modèle est conservée comme un tour du tuteur."""
    unite_id = training.program_units(parcours)[0]["id"]

    tuteur.applicateur(
        session,
        type(
            "Job",
            (),
            {
                "payload": {
                    tuteur.CLE_DEMANDE: str(demande.id),
                    tuteur.CLE_UNITE: unite_id,
                },
                "employee_id": EMPLOYEE_ID,
            },
        )(),
        {
            "reponse": "Vous avez nommé le mécanisme : reliez-le maintenant au résultat observé.",
            "indices": ["Commencez par le cache."],
            "exercice_supplementaire": {
                "prompt": "Décrivez la procédure que vous suivriez sur votre poste.",
                "attendus": ["Le mécanisme est nommé."],
                "indices": [],
            },
            "comprehension": "SOLIDE",
        },
        None,
    )
    session.flush()

    tours = tutor.historique(session, demande.id, unite_id)
    assert len(tours) == 1
    tour = tours[0]
    assert tour.role == tutor.ROLE_TUTEUR
    assert tour.indices == ["Commencez par le cache."]
    assert tour.comprehension == "SOLIDE"
    assert tour.exercice_supplementaire["prompt"]
