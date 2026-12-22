"""Les politiques de sourcing du worker, une par une.

Le worker est l'**autorité** sur ce qu'un agent peut citer : le modèle
produit un contenu, et le serveur vérifie que ce contenu s'ancre sur ce
qu'il a lui-même proposé. Quatre politiques sont en jeu :

1. **`MARCHE`** — l'exigence de marché cite une compétence **reçue** et
   des **sources reçues**, dont la date est celle du serveur ;
2. **`UNITE`** — le contenu pédagogique ne désigne qu'une unité **du
   parcours**, celle que le serveur a cataloguée ;
3. **`CONVERSATION`** — la conversation ne s'ancre pas sur un catalogue :
   son ancrage est vérifié ailleurs — l'unité visée doit exister dans le
   parcours — et le tour est écrit par le serveur ;
4. **`FAIT`** — l'inférence d'écart s'appuie sur les **faits** reçus,
   annonce la **cible** du serveur, et ne cite que les **exigences de
   marché** reçues pour cet écart.

Ces tests n'utilisent **aucun** fournisseur : ils appellent directement
les contrôles du worker, et le double qui produit la sortie.
"""

from __future__ import annotations

import json

import pytest

from app.agents import tuteur
from app.db.seed import EMPLOYEE_ID
from app.services import agent_registry
from app.services.llm.base import ReponseLLM
from app.worker import (
    SortieInvalide,
    _controler_ancrages,
    _controler_ancrages_entretien,
    _controler_exigences_marche,
    _controler_faits,
    _controler_veille_metier,
)


# ---------------------------------------------------------------------------
# MARCHE — les exigences du marché
# ---------------------------------------------------------------------------


def _charge_marche() -> dict:
    """Catalogue reçu, tel que le worker le conserve dans le travail."""
    return {
        "competences": [
            {"code": "docker", "libelle": "Docker", "requetes": ["github:docker/docker"]},
            {"code": "react", "libelle": "React", "requetes": ["npm:react"]},
        ],
        "sources": [
            {
                "url": "https://api.github.com/repos/docker/docker/releases/latest",
                "date": "2026-12-09",
                "date_publication": "2026-12-09",
                "titre": "docker/docker — dernière version",
                "type": "WEB",
                "fournisseur": "REGISTRES",
            }
        ],
    }


def _exigence_marche() -> dict:
    """Exigence conforme : compétence reçue, source reçue, date du serveur."""
    return {
        "competence": "docker",
        "exigence": "Le marché attend la version courante de Docker.",
        "nature": "TECHNOLOGIE",
        "importance": "IMPORTANTE",
        "explicite": "Une version ancienne ne reçoit plus les correctifs.",
        "sources": [
            {
                "url": "https://api.github.com/repos/docker/docker/releases/latest",
                "date": "2026-12-09",
                "titre": "docker/docker — dernière version",
            }
        ],
    }


def test_une_exigence_conforme_est_acceptee() -> None:
    """La règle ne refuse pas ce qui est juste."""
    _controler_veille_metier({"exigences": [_exigence_marche()]}, _charge_marche())


def test_une_competence_non_proposee_est_refusee() -> None:
    """Le modèle ne peut pas viser une compétence que le serveur n'a pas donnée."""
    exigence = _exigence_marche()
    exigence["competence"] = "kubernetes"

    with pytest.raises(SortieInvalide, match="compétence"):
        _controler_veille_metier({"exigences": [exigence]}, _charge_marche())


def test_une_source_non_fournie_est_refusee() -> None:
    """Une source inventée est une source qui n'a pas été consultée."""
    exigence = _exigence_marche()
    exigence["sources"][0]["url"] = "https://example.org/fabrication"

    with pytest.raises(SortieInvalide, match="source"):
        _controler_veille_metier({"exigences": [exigence]}, _charge_marche())


def test_une_date_reecrite_est_refusee() -> None:
    """La date est celle du serveur : la réécrire, c'est inventer la source."""
    exigence = _exigence_marche()
    exigence["sources"][0]["date"] = "2020-01-01"

    with pytest.raises(SortieInvalide, match="date"):
        _controler_veille_metier({"exigences": [exigence]}, _charge_marche())


def test_une_exigence_sans_source_est_refusee() -> None:
    """Une exigence sans source est une opinion, pas un état du marché."""
    exigence = _exigence_marche()
    exigence["sources"] = []

    with pytest.raises(SortieInvalide, match="source"):
        _controler_veille_metier({"exigences": [exigence]}, _charge_marche())


def test_une_production_vide_est_refusee() -> None:
    """Une production qui ne dit rien ne passe pas."""
    with pytest.raises(SortieInvalide, match="exigence"):
        _controler_veille_metier({"exigences": []}, _charge_marche())


# ---------------------------------------------------------------------------
# UNITE — le contenu pédagogique
# ---------------------------------------------------------------------------


def _charge_unites() -> dict:
    """Catalogue d'unités reçu, tel que le worker le conserve."""
    return {
        "unites": [
            {"id": "unite-1", "titre": "Premier labo", "minutes": 55},
            {"id": "unite-2", "titre": "Second labo", "minutes": 45},
        ]
    }


def test_un_contenu_ancre_sur_les_unites_recues_est_accepte() -> None:
    """La règle ne refuse pas ce qui est juste."""
    _controler_ancrages(
        {"unites": [{"unite": "unite-1", "raison": "Une raison suffisante."}]},
        _charge_unites(),
        "UNITE",
    )


def test_une_unite_non_proposee_est_refusee() -> None:
    """Le contenu ne peut pas désigner une unité absente du parcours."""
    with pytest.raises(SortieInvalide, match="serveur"):
        _controler_ancrages(
            {"unites": [{"unite": "unite-inventee", "raison": "Une raison suffisante."}]},
            _charge_unites(),
            "UNITE",
        )


def test_un_catalogue_vide_est_refuse() -> None:
    """Sans catalogue, il n'y a rien contre quoi vérifier l'ancrage."""
    with pytest.raises(SortieInvalide, match="catalogue"):
        _controler_ancrages(
            {"unites": [{"unite": "unite-1", "raison": "Une raison suffisante."}]},
            {"unites": []},
            "UNITE",
        )


# ---------------------------------------------------------------------------
# CONVERSATION — le tuteur
# ---------------------------------------------------------------------------


def test_la_politique_du_tuteur_est_la_conversation() -> None:
    """Le tuteur n'est ancré sur aucun catalogue : c'est déclaré."""
    from app.services import agent_registry

    agent = agent_registry.obtenir(tuteur.AGENT)
    assert agent.politique_citations == "CONVERSATION"


def test_une_reponse_de_tuteur_est_acceptee_sans_catalogue() -> None:
    """La conversation n'exige aucun ancrage de catalogue : c'est son principe."""
    from app.worker import _valider

    charge = {
        "reponse": "Reliez le mécanisme au résultat observé sur votre poste.",
        "indices": ["Commencez par le cache."],
        "exercice_supplementaire": None,
        "comprehension": "SOLIDE",
        "question_suivante": None,
    }
    valide = _valider(json.dumps(charge, ensure_ascii=False), agent_registry.obtenir(tuteur.AGENT))
    assert valide["comprehension"] == "SOLIDE"


# ---------------------------------------------------------------------------
# ENTRETIEN — les questions de l'agent d'entretien
# ---------------------------------------------------------------------------


def _charge_entretien() -> dict:
    """Sources reçues par l'agent « question d'entretien »."""
    return {
        "sources": [
            {
                "source": "cv_experience_1",
                "texte": "Maintenance du parc Docker — exploitation",
                "citation": "Maintenance du parc Docker",
            },
            {
                "source": "objectif",
                "texte": "Renforcer la maîtrise de l'industrialisation.",
                "citation": "",
            },
        ]
    }


def test_les_agents_d_entretien_ne_suivent_pas_la_politique_document() -> None:
    """Une question d'entretien ne cite pas de ligne de document."""
    from app.services import agent_registry

    for nom in ("interviewer", "interviewer_questions"):
        agent = agent_registry.obtenir(nom)
        assert agent.politique_citations == "ENTRETIEN"


def test_une_question_avec_un_ancrage_verbatim_est_acceptee() -> None:
    """L'extrait cité est présent dans la source reçue."""
    charge = _charge_entretien()
    sortie = {
        "question": "Sur la maintenance du parc Docker, quelle procédure avez-vous appliquée ?",
        "theme": "daily",
        "elements_attendus": ["procédure appliquée"],
        "ancrages": [
            {"source": "cv_experience_1", "extrait": "Maintenance du parc Docker"}
        ],
    }
    _controler_ancrages_entretien(sortie, charge)


def test_une_question_sans_ancrage_est_acceptee() -> None:
    """Une question ouverte ne cite aucun élément du parcours."""
    charge = _charge_entretien()
    sortie = {
        "question": "Comment décrivez-vous votre travail quotidien ?",
        "theme": "daily",
        "elements_attendus": [],
        "ancrages": [],
    }
    _controler_ancrages_entretien(sortie, charge)


def test_une_relance_sans_ancrages_est_acceptee() -> None:
    """La relance d'entretien n'a pas de champ ancrages dans son schéma."""
    sortie = {
        "question": "Quel outil avez-vous utilisé pour ce pipeline ?",
        "theme": "daily",
        "elements_attendus": ["outil utilisé"],
    }
    _controler_ancrages_entretien(sortie, {"theme": "daily", "reponse": "..."})


def test_un_ancrage_sur_une_source_inconnue_est_refuse() -> None:
    """La question ne peut pas désigner une source que le serveur n'a pas fournie."""
    charge = _charge_entretien()
    sortie = {
        "question": "Sur votre expérience précédente, que faisiez-vous ?",
        "theme": "daily",
        "elements_attendus": [],
        "ancrages": [
            {"source": "source_inconnue", "extrait": "Maintenance du parc Docker"}
        ],
    }
    with pytest.raises(SortieInvalide, match="source"):
        _controler_ancrages_entretien(sortie, charge)


def test_un_ancrage_dont_l_extrait_est_absent_est_refuse() -> None:
    """Un extrait reformulé ou inventé n'est pas une citation verbatim."""
    charge = _charge_entretien()
    sortie = {
        "question": "Sur le cluster Kubernetes, que faisiez-vous ?",
        "theme": "daily",
        "elements_attendus": [],
        "ancrages": [
            {"source": "cv_experience_1", "extrait": "cluster Kubernetes en production"}
        ],
    }
    with pytest.raises(SortieInvalide, match="extrait"):
        _controler_ancrages_entretien(sortie, charge)


# ---------------------------------------------------------------------------
# ITEM — la relecture qualitative des réponses libres
# ---------------------------------------------------------------------------


def _charge_relecture() -> dict:
    """Charge utile de l'agent « relecteur » : les items du serveur."""
    from types import SimpleNamespace
    from uuid import uuid4

    from app.agents import relecteur

    evaluation = SimpleNamespace(
        id=uuid4(), method=SimpleNamespace(value="CASE_ANALYSIS")
    )
    return relecteur.preparer_charge(
        evaluation=evaluation,
        items=[
            {
                "id": "ca-q1",
                "question": "Quels faits retenez-vous ?",
                "attendu": ["faits observés", "hypothèses"],
                "reponse": "Les faits observés sont les mesures ; les hypothèses restent à confirmer.",
            },
            {
                "id": "ca-q2",
                "question": "Quelle décision prenez-vous ?",
                "attendu": ["décision conditionnelle"],
                "reponse": "La décision reste conditionnelle à la vérification des mesures.",
            },
        ],
        donnees_reelles=False,
    )


def _sortie_relecture(item_ids: list[str]) -> dict:
    """Sortie conforme de l'agent : un item relu par item du catalogue."""
    return {
        "items": [
            {
                "item": identifiant,
                "verdict": "SOLIDE",
                "resume": "La réponse distingue les faits observés et les hypothèses à confirmer.",
                "points_forts": ["Les faits observés sont nommés."],
                "points_a_ameliorer": [],
                "citations": [{"extrait": "Les faits observés"}],
            }
            for identifiant in item_ids
        ]
    }


def test_une_relecture_ancree_sur_les_items_du_serveur_est_acceptee() -> None:
    """Chaque item relu désigne un item réellement proposé par le serveur."""
    charge = _charge_relecture()
    sortie = _sortie_relecture(["ca-q1", "ca-q2"])
    _controler_ancrages(sortie, charge, "ITEM")


def test_une_relecture_d_un_item_non_propose_est_refusee() -> None:
    """Le relecteur ne peut pas relire un item absent du catalogue."""
    charge = _charge_relecture()
    sortie = _sortie_relecture(["ca-q1", "ca-q2", "ca-q99"])
    with pytest.raises(SortieInvalide, match="serveur"):
        _controler_ancrages(sortie, charge, "ITEM")


def test_la_sortie_du_relecteur_passe_le_schema_strict_et_l_ancrage() -> None:
    """La sortie du relecteur valide le schéma puis l'ancrage de sa politique."""
    from app.agents import relecteur
    from app.worker import _valider

    agent = agent_registry.obtenir(relecteur.AGENT)
    charge = _charge_relecture()
    sortie = json.dumps(_sortie_relecture(["ca-q1", "ca-q2"]), ensure_ascii=False)
    valide = _valider(sortie, agent)
    _controler_ancrages(valide, charge, agent.politique_citations)


# ---------------------------------------------------------------------------
# FAIT + MARCHE — l'inférence d'écart
# ---------------------------------------------------------------------------


def _charge_ecarts() -> dict:
    """Catalogue d'écarts reçu, tel que le worker le conserve."""
    return {
        "ecarts": [
            {
                "id": "ecart-1",
                "cible": 70,
                "divergence": "ENTRAINEMENT_POSITIF",
                "faits": [{"id": "fait-1"}, {"id": "fait-2"}],
                "exigences_marche": [
                    {
                        "id": "exigence-1",
                        "exigence": "Version courante de l'outil",
                        "nature": "TECHNOLOGIE",
                    },
                    {
                        "id": "exigence-2",
                        "exigence": "Compose",
                        "nature": "OUTIL",
                    },
                ],
            }
        ]
    }


def _inference() -> dict:
    """Inférence conforme : fait reçu, cible du serveur, exigence reçue."""
    return {
        "ecart": "ecart-1",
        "texte": "Le poste reste sur une version ancienne de l'outil.",
        "cible": 70,
        "divergence": "ENTRAINEMENT_POSITIF",
        "faits": [{"fait": "fait-1", "portee": "POSITIVE"}],
        "exigences_marche": [{"exigence": "exigence-1", "portee": "NEGATIVE"}],
        "nouveaux_outils": [],
        "obsolescence": None,
    }


def test_une_inference_conforme_est_acceptee() -> None:
    """La règle ne refuse pas ce qui est juste."""
    _controler_faits({"inferences": [_inference()]}, _charge_ecarts())
    _controler_exigences_marche({"inferences": [_inference()]}, _charge_ecarts())


def test_un_fait_qui_n_appartient_pas_a_l_ecart_est_refuse() -> None:
    """Une inférence ne cite que les faits de son propre écart."""
    inference = _inference()
    inference["faits"] = [{"fait": "fait-d-autre-ecart", "portee": "POSITIVE"}]

    with pytest.raises(SortieInvalide, match="fait"):
        _controler_faits({"inferences": [inference]}, _charge_ecarts())


def test_une_cible_modifiee_est_refusee() -> None:
    """La cible appartient au serveur : le modèle l'annonce, il ne la fixe pas."""
    inference = _inference()
    inference["cible"] = 95

    with pytest.raises(SortieInvalide, match="cible"):
        _controler_faits({"inferences": [inference]}, _charge_ecarts())


def test_une_exigence_de_marche_inconnue_est_refusee() -> None:
    """L'exigence citée doit avoir été proposée pour cet écart."""
    inference = _inference()
    inference["exigences_marche"] = [{"exigence": "exigence-inventee", "portee": "NEGATIVE"}]

    with pytest.raises(SortieInvalide, match="exigence"):
        _controler_exigences_marche({"inferences": [inference]}, _charge_ecarts())


def test_un_outil_non_signale_par_le_marche_est_refuse() -> None:
    """Le marché signale les outils nouveaux : le serveur ne les devine pas."""
    inference = _inference()
    inference["nouveaux_outils"] = ["Kubernetes"]

    with pytest.raises(SortieInvalide, match="outil"):
        _controler_exigences_marche({"inferences": [inference]}, _charge_ecarts())


def test_un_outil_signale_par_le_marche_est_accepte() -> None:
    """L'outil que le marché a signalé peut être cité."""
    inference = _inference()
    inference["nouveaux_outils"] = ["Compose"]

    _controler_exigences_marche({"inferences": [inference]}, _charge_ecarts())


def test_une_exigence_citee_par_son_texte_exact_est_acceptee() -> None:
    """Le texte exact d'une exigence reçue est résolu vers son identifiant."""
    inference = _inference()
    inference["exigences_marche"] = [
        {"exigence": "Version courante de l'outil", "portee": "NEGATIVE"}
    ]

    _controler_exigences_marche({"inferences": [inference]}, _charge_ecarts())


def test_une_exigence_reformulee_est_refusee() -> None:
    """Une reformulation du texte n'est pas une citation : elle est refusée."""
    inference = _inference()
    inference["exigences_marche"] = [
        {"exigence": "Il faut la version actuelle de l'outil", "portee": "NEGATIVE"}
    ]

    with pytest.raises(SortieInvalide, match="exigence"):
        _controler_exigences_marche({"inferences": [inference]}, _charge_ecarts())


def test_une_obsolescence_sans_exigence_citee_est_refusee() -> None:
    """Une obsolescence s'établit par une exigence : sans elle, c'est une opinion."""
    inference = _inference()
    inference["exigences_marche"] = []
    inference["obsolescence"] = "La version employée est obsolète."

    with pytest.raises(SortieInvalide, match="obsolescence"):
        _controler_exigences_marche({"inferences": [inference]}, _charge_ecarts())


# ---------------------------------------------------------------------------
# Le chemin de transfert : fail-closed, et vérifié avant l'appel
# ---------------------------------------------------------------------------


def test_une_charge_synthetique_refusee_hors_organisation_synthetique(
    session, monkeypatch
) -> None:
    """Une charge qui se déclare synthétique sur une organisation réelle est refusée."""
    from app.agents import formateur
    from app.models import AgentJob
    from app.worker import _chemin_transfert_valide

    monkeypatch.setattr(
        "app.core.tenant.organisation_synthetique", lambda _session: False
    )
    job = AgentJob(
        agent_name=formateur.AGENT,
        employee_id=EMPLOYEE_ID,
        dedup_key="test-synthetique-refuse",
        payload={"donnees_reelles": False},
        status="PENDING",
    )
    session.add(job)
    session.flush()

    autorise, code = _chemin_transfert_valide(
        session, job, agent_registry.obtenir(formateur.AGENT)
    )

    assert autorise is False
    assert code == "CHARGE_SYNTHETIQUE_REFUSEE"


def test_une_charge_publique_passe_partout(session, monkeypatch) -> None:
    """La charge publique ne dépend d'aucune organisation : elle passe."""
    from app.agents import veille_metier
    from app.models import AgentJob
    from app.worker import _chemin_transfert_valide

    monkeypatch.setattr(
        "app.core.tenant.organisation_synthetique", lambda _session: False
    )
    job = AgentJob(
        agent_name=veille_metier.AGENT,
        employee_id=None,
        dedup_key="test-charge-publique",
        payload={"donnees_reelles": False},
        status="PENDING",
    )
    session.add(job)
    session.flush()

    autorise, code = _chemin_transfert_valide(
        session, job, agent_registry.obtenir(veille_metier.AGENT)
    )

    assert autorise is True
    assert code is None


def test_une_charge_reelle_exige_le_consentement(session) -> None:
    """Sans accord du collaborateur, une charge réelle n'est jamais transmise."""
    from app.models import AgentJob
    from app.worker import _chemin_transfert_valide

    job = AgentJob(
        agent_name="tuteur",
        employee_id=EMPLOYEE_ID,
        dedup_key="test-charge-reelle",
        payload={"donnees_reelles": True},
        status="PENDING",
    )
    session.add(job)
    session.flush()

    autorise, code = _chemin_transfert_valide(
        session, job, agent_registry.obtenir(tuteur.AGENT)
    )

    assert autorise is False
    assert code == "CONSENTEMENT_IA_RETIRE"
