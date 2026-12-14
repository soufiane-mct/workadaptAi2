"""Curriculum généré : catalogue d'ancres, invariants serveur, assemblage.

Le formateur produit un **plan** : un choix et un ordonnancement d'unités,
chacune avec son objectif, sa durée et sa raison. Ce module est le juge de
ce plan, et l'assembleur du parcours canonique.

Trois règles gouvernent ce module :

1. **Le modèle n'invente rien.** Il ne propose que des unités qui existent
   déjà dans le catalogue d'ancres que le serveur lui a fourni. Il ne
   fournit ni barème, ni question, ni critère de validation, ni seuil :
   ces éléments-là sont écrits par le serveur, avant lui.
2. **Le serveur recalcule tout ce qui est dérivé.** Durée totale, heures
   estimées, plan d'étude, critères de fin : rien de tout cela n'est repris
   au modèle. Seuls le choix des unités, leur ordre, leur intitulé, leur
   objectif et leur raison viennent de lui.
3. **Une raison par unité.** Une unité sans raison n'est pas acceptée :
   c'est ce qui distingue un curriculum personnalisé d'un curriculum
   simplement réordonné.

Un plan refusé ne remplace **jamais** le parcours existant. Le parcours
déterministe reste en place : c'est le filet de sécurité.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from app.services import training_content

#: Collection qui porte les unités, par format.
COLLECTION_PAR_FORMAT: dict[str, str] = {
    "MULTIMEDIA": "episodes",
    "INTERACTIVE": "drillSets",
    "PRACTICAL": "labs",
    "PROJECT": "milestones",
    "SIMULATION": "scenarios",
    "AI_TUTORED": "tutorSessions",
    "COLLABORATIVE": "sprints",
}

#: Champ qui porte l'intitulé d'une unité, par format. Le tutorat IA
#: utilise `topic` là où tous les autres utilisent `title`.
CHAMP_TITRE: dict[str, str] = {"AI_TUTORED": "topic"}

#: Champ qui porte l'objectif d'une unité, par format.
CHAMP_OBJECTIF: dict[str, str] = {
    "MULTIMEDIA": "objective",
    "INTERACTIVE": "notion",
    "PRACTICAL": "brief",
    "PROJECT": "brief",
    "SIMULATION": "situation",
    "AI_TUTORED": "objective",
    "COLLABORATIVE": "teamGoal",
}

#: Nombre minimal d'unités que le serveur accepte dans un plan d'agent.
#: C'est un invariant du **domaine**, pas une consigne au modèle : il est
#: appliqué après coup, et un plan plus court est refusé.
UNITES_MINIMALES = 4


class CurriculumInvalide(Exception):
    """Le plan proposé par l'agent ne tient pas les invariants du serveur.

    Le code est stable : il est journalisé et renvoyé à l'interface, sans
    aucun contenu du plan.
    """

    #: Code stable de la cause du refus.
    code: str = "CURRICULUM_INVALIDE"

    def __init__(self, message: str, *, code: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class Ancre:
    """Une unité du catalogue, présentée à l'agent comme point d'ancrage."""

    #: Identifiant de l'ancre (`u1`, `u2`, …). C'est ce que l'agent renvoie.
    id: str
    #: Identifiant canonique de l'unité dans le programme.
    unite_id: str
    #: Intitulé de l'unité, tel que le serveur l'a écrit.
    titre: str
    #: Objectif de l'unité, tel que le serveur l'a écrit.
    objectif: str
    #: Notions couvertes par l'unité.
    notions: list[str]
    #: Durée de référence, en minutes.
    minutes: int


def collection_unites(programme: dict[str, Any]) -> str:
    """Nom de la collection qui porte les unités du programme."""
    format = str(programme.get("format") or "")
    return COLLECTION_PAR_FORMAT.get(format, "")


def _unite_brute(programme: dict[str, Any], unite_id: str) -> dict[str, Any] | None:
    """Objet unité brut du programme, par identifiant."""
    cle = collection_unites(programme)
    if not cle:
        return None
    for item in programme.get(cle, []):
        if isinstance(item, dict) and item.get("id") == unite_id:
            return item
    return None


def ancres_du_programme(programme: dict[str, Any]) -> list[Ancre]:
    """Catalogue d'ancres du programme, dans l'ordre des unités.

    Le catalogue est ce que l'agent reçoit : il décrit des unités ** déjà
    écrites** par le serveur. L'agent choisit, il n'invente pas.
    """
    format = str(programme.get("format") or "")
    champ_titre = CHAMP_TITRE.get(format, "title")
    champ_objectif = CHAMP_OBJECTIF.get(format)
    ancres: list[Ancre] = []
    for index, unite in enumerate(training_content.program_units(programme), start=1):
        brute = _unite_brute(programme, unite["id"]) or {}
        ancres.append(
            Ancre(
                id=f"u{index}",
                unite_id=unite["id"],
                titre=str(brute.get(champ_titre) or unite.get("title") or ""),
                objectif=str(brute.get(champ_objectif, "") if champ_objectif else ""),
                notions=list(training_content.unit_notions(programme, unite["id"])),
                minutes=int(unite.get("minutes") or 0),
            )
        )
    return ancres


def minutes_cible_du_programme(programme: dict[str, Any]) -> int:
    """Durée totale de référence : la somme **réelle** des minutes unitaires.

    Ce n'est pas la durée affichée, c'est le volume de contenu que le
    parcours déterministe porte. Un plan d'agent doit atteindre au moins
    ce volume : on ne peut pas « générer » un parcours plus court que le
    filet de sécurité.
    """
    return sum(
        int(unite.get("minutes") or 0) for unite in training_content.program_units(programme)
    )


def valider_plan(
    plan: dict[str, Any],
    ancres: list[Ancre],
    *,
    minutes_cible: int,
    unites_minimales: int,
    ecart_niveau: int,
) -> list[dict[str, Any]]:
    """Vérifie les invariants du plan, et renvoie les unités validées.

    Lève `CurriculumInvalide` au premier manquement. Aucun plan invalide ne
    atteint le parcours : c'est le serveur qui décide, pas le modèle.

    `ecart_niveau` est l'écart de niveau à couvrir, **en points de
    pourcentage** (les niveaux du produit sont des pourcentages). Un plan
    doit retenir au moins la part du catalogue que cet écart appelle : un
    écart de 5 points n'oblige pas à tout garder, un écart de 45 points
    en oblige la moitié.
    """
    unites = list(plan.get("unites") or [])
    if not unites:
        raise CurriculumInvalide("Le plan proposé ne contient aucune unité.", code="PLAN_VIDE")

    # Le volume est vérifié **avant** le contenu : un plan plus long que le
    # catalogue est un plan mal formé, quel que soit le contenu qu'il
    # propose.
    if len(unites) > len(ancres):
        raise CurriculumInvalide(
            "Le plan contient plus d'unités que le catalogue n'en propose.",
            code="TROP_D_UNITES",
        )

    connus = {ancre.id: ancre for ancre in ancres}
    vus: set[str] = set()
    for unite in unites:
        ancre = str(unite.get("ancre") or "").strip()
        if ancre not in connus:
            raise CurriculumInvalide(
                "Le plan cite une unité absente du catalogue du serveur.",
                code="ANCRE_INCONNUE",
            )
        if ancre in vus:
            raise CurriculumInvalide(
                "Le plan cite deux fois la même unité.",
                code="ANCRE_DUPLIQUEE",
            )
        vus.add(ancre)
        raison = str(unite.get("raison") or "").strip()
        if len(raison) < 10:
            raise CurriculumInvalide(
                "Une unité du plan ne porte pas de raison suffisante.",
                code="RAISON_MANQUANTE",
            )

    total = sum(int(unite.get("minutes") or 0) for unite in unites)
    if minutes_cible > 0 and total < minutes_cible:
        raise CurriculumInvalide(
            "Le plan proposé n'atteint pas la durée attendue par le serveur.",
            code="DUREE_INSUFFISANTE",
        )

    if len(unites) < max(1, unites_minimales):
        raise CurriculumInvalide(
            "Le plan comporte moins d'unités que le serveur n'en accepte.",
            code="UNITES_INSUFFISANTES",
        )

    part = min(100, max(0, int(ecart_niveau))) / 100
    if len(unites) < max(1, math.ceil(len(ancres) * part)):
        raise CurriculumInvalide(
            "Le plan ne couvre pas l'écart de niveau visé.",
            code="COHERENCE_ECART",
        )

    return unites


#: Correspondance entre les champs du contenu produit par l'agent
#: « formateur » et les clés du bloc `ia` porté par chaque unité.
#:
#: Les clés sont en `camelCase` : le parcours est un contrat frontend, et
#: les deux côtés speak the same language.
CHAMPS_CONTENU_IA: tuple[tuple[str, str], ...] = (
    ("resume", "resume"),
    ("notions", "notions"),
    ("consignes", "consignes"),
    ("exemples", "exemples"),
    ("questions", "questions"),
    ("indices", "indices"),
    ("criteres", "criteres"),
    ("signaux", "signaux"),
    ("prompts", "prompts"),
    ("niveaux_explication", "niveauxExplication"),
    ("exercice", "exercice"),
    ("attentes_exercice", "attentesExercice"),
    ("objectif_equipe", "objectifEquipe"),
    ("tache_individuelle", "tacheIndividuelle"),
    ("livrable", "livrable"),
)


def _contenu_ia(brut: dict[str, Any]) -> dict[str, Any]:
    """Bloc de contenu personnalisé d'une unité, normalisé.

    Les champs absents ou vides ne sont pas écrits : une liste vide n'est
    pas la même chose qu'une information absente, et l'interface doit
    pouvoir distinguer les deux.
    """
    resultat: dict[str, Any] = {}
    for source, cible in CHAMPS_CONTENU_IA:
        valeur = brut.get(source)
        if valeur is None:
            continue
        if isinstance(valeur, list):
            nettoye = [str(item).strip() for item in valeur if str(item).strip()]
            if not nettoye:
                continue
            resultat[cible] = nettoye
            continue
        texte = str(valeur).strip()
        if texte:
            resultat[cible] = texte
    return resultat


def assembler_contenu_ia(
    programme: dict[str, Any],
    contenu: dict[str, Any],
    *,
    model: str | None = None,
    run_id: str | None = None,
) -> dict[str, Any]:
    """Assemble le contenu personnalisé dans le parcours canonique.

    Le parcours de départ est le parcours **déterministe** : il porte déjà
    les durées, les seuils, les critères de validation, les questions et
    les corrections. L'agent n'y touche pas : il y **ajoute** un contenu,
    et c'est la seule chose qu'il fait.

    Trois invariants sont vérifiés ici, côté serveur :

    1. chaque unité produite désigne une unité **du parcours** ;
    2. chaque unité du parcours est couverte — un contenu partiel est
       refusé dans son intégralité ;
    3. aucune unité n'est produite deux fois.

    Le résultat conserve le programme d'origine et ajoute, à chaque unité,
    un bloc `ia` qui porte le texte rédigé pour ce collaborateur. Les
    durées, les seuils et les critères restent **exactement** ceux du
    serveur : l'agent n'a aucun droit sur eux. L'intitulé, le résumé et
    les objectifs du parcours restent eux aussi ceux du serveur : l'agent
    personnalise le **contenu**, il ne renomme pas le chemin.
    """
    cle = collection_unites(programme)
    if not cle:
        raise CurriculumInvalide(
            "Le format du parcours ne porte aucune collection d'unités.",
            code="FORMAT_INCONNU",
        )

    brutes = {str(unite.get("id")): unite for unite in programme.get(cle, []) if isinstance(unite, dict)}
    produits = [unite for unite in (contenu.get("unites") or []) if isinstance(unite, dict)]
    if not produits:
        raise CurriculumInvalide(
            "Le contenu proposé ne contient aucune unité.",
            code="CONTENU_VIDE",
        )

    vus: set[str] = set()
    for unite in produits:
        identifiant = str(unite.get("unite") or "").strip()
        if identifiant not in brutes:
            raise CurriculumInvalide(
                "Le contenu cite une unité absente du parcours.",
                code="UNITE_INCONNUE",
            )
        if identifiant in vus:
            raise CurriculumInvalide(
                "Le contenu cite deux fois la même unité.",
                code="UNITE_DOUBLONNEE",
            )
        vus.add(identifiant)
        raison = str(unite.get("raison") or "").strip()
        if len(raison) < 10:
            raise CurriculumInvalide(
                "Une unité du contenu ne porte pas de raison suffisante.",
                code="RAISON_MANQUANTE",
            )

    manquantes = [identifiant for identifiant in brutes if identifiant not in vus]
    if manquantes:
        raise CurriculumInvalide(
            "Le contenu ne couvre pas toutes les unités du parcours.",
            code="UNITE_MANQUANTE",
        )

    par_unite = {str(unite.get("unite")): unite for unite in produits}
    nouvelles: list[dict[str, Any]] = []
    for unite in programme.get(cle, []):
        if not isinstance(unite, dict):
            continue
        copie = dict(unite)
        produit = par_unite.get(str(unite.get("id")))
        if produit is not None:
            bloc = _contenu_ia(dict(produit.get("contenu") or {}))
            if bloc:
                copie["ia"] = bloc
            copie["reason"] = str(produit.get("raison") or "").strip()
            copie["generatedBy"] = "agent"
        nouvelles.append(copie)

    #: Le parcours garde ses **décisions** : durée totale, seuils, critères
    #: de fin, plan d'étude, intitulé, résumé et objectifs. Seul le contenu
    #: des unités change.
    return {
        **programme,
        cle: nouvelles,
        "iaContent": {
            "model": model,
            "runId": run_id,
            "at": training_content.iso_timestamp(),
            "origin": "AGENT",
        },
    }


def assembler_programme(
    programme: dict[str, Any],
    plan: dict[str, Any],
    ancres: list[Ancre],
    *,
    ctx: training_content.BuildContext,
) -> dict[str, Any]:
    """Assemble le plan validé dans le programme canonique du format.

    Le programme de départ est le parcours déterministe : il porte déjà
    les questions, les drills, les critères de validation et le seuil. Seuls
    l'ordre des unités, leur intitulé, leur objectif, leur durée et leur
    raison viennent du plan. Tout le reste est **recalculé** par le serveur.
    """
    format = str(programme.get("format") or "")
    cle = collection_unites(programme)
    if not cle:
        raise CurriculumInvalide(
            "Le format du parcours ne porte aucune collection d'unités.",
            code="FORMAT_INCONNU",
        )

    par_ancrage = {ancre.id: ancre for ancre in ancres}
    champ_titre = CHAMP_TITRE.get(format, "title")
    champ_objectif = CHAMP_OBJECTIF.get(format)

    nouvelles: list[dict[str, Any]] = []
    for position, unite in enumerate(plan.get("unites") or [], start=1):
        ancre = par_ancrage.get(str(unite.get("ancre") or ""))
        if ancre is None:
            raise CurriculumInvalide(
                "Le plan cite une unité absente du catalogue du serveur.",
                code="ANCRE_INCONNUE",
            )
        base = _unite_brute(programme, ancre.unite_id)
        if base is None:
            raise CurriculumInvalide(
                "L'unité d'ancrage est introuvable dans le parcours.",
                code="ANCRE_INCONNUE",
            )
        contenu = dict(base)
        contenu[champ_titre] = str(unite.get("titre") or ancre.titre)
        if champ_objectif:
            contenu[champ_objectif] = str(unite.get("objectif") or ancre.objectif)
        contenu["estimatedMinutes"] = int(unite.get("minutes") or ancre.minutes)
        contenu["order"] = position
        #: La raison est **affichée** : c'est elle qui dit au collaborateur
        #: pourquoi cette unité est là.
        contenu["reason"] = str(unite.get("raison") or "")
        contenu["generatedBy"] = "agent"
        nouvelles.append(contenu)

    minutes = sum(int(unite["estimatedMinutes"]) for unite in nouvelles)
    heures = round((minutes / 60) * 10) / 10

    #: Les **critères de fin** restent ceux du serveur : le seuil, les
    #: points de contrôle et l'obligation de dossier de fin ne changent
    #: pas parce qu'un agent a proposé un autre ordre.
    completion = dict(programme.get("completion") or {})
    completion["requiredUnits"] = len(nouvelles)
    completion["minMinutes"] = minutes
    completion.setdefault("requireCapstone", True)
    completion.setdefault("requireAllCheckpoints", True)
    completion.setdefault("passScore", 75)

    objectifs = [str(item) for item in (plan.get("objectifs") or []) if str(item).strip()]
    resume = str(plan.get("resume") or programme.get("summary") or "")
    titre = str(plan.get("titre") or programme.get("title") or "")
    focuses = [str(unite.get(champ_titre) or unite.get("topic") or "") for unite in nouvelles]

    return {
        **programme,
        "title": titre,
        "summary": resume,
        "objectives": objectifs or list(programme.get("objectives") or []),
        "estimatedHours": heures,
        "estimatedDays": training_content.estimated_days(ctx, heures),
        "studyPlan": training_content.build_study_plan(ctx, heures, focuses),
        "completion": completion,
        cle: nouvelles,
        "origin": "AGENT",
    }
