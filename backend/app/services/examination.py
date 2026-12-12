"""Composition d'épreuve : le barème reste la propriété du serveur.

Ce module porte la séparation des rôles entre l'agent « évaluateur » et le
serveur, et elle est **stricte** :

- l'agent **compose** le contenu libre de l'épreuve : la **mise en
  situation** proposée au collaborateur et le **corrigé** de chaque question ;
- le serveur garde **tout** ce qui décide : les questions à choix, les
  options, la clé de correction, les points, les pondérations, les exigences
  éliminatoires, les thèmes attendus, le seuil, et la correction elle-même.

Pourquoi cette frontière : la clé de correction n'est pas un contenu, c'est
une **décision**. Un agent qui choisirait la bonne réponse d'une question à
choix pourrait rendre l'épreuve sans valeur — et le serveur n'aurait plus
rien à dire sur la note. Le projet impose que l'agent produise un contenu
et jamais une décision : la clé reste donc au serveur, et l'agent ne voit
même pas les options.

Ce que l'agent peut voir, en revanche, c'est le **contexte** de l'épreuve :
la compétence, le sujet, le niveau visé et la liste des **questions
ouvertes** de l'épreuve. Il n'y a pas d'item « à choix » dans ce catalogue :
une question à choix ne peut pas recevoir une situation rédigée par un
modèle, car cette situation pourrait nommer la bonne réponse avant la
passation.

Le corrigé, lui, est produit pour **tous** les items ouverts, et il n'est
divulgué qu'**après** la correction : c'est un retour pédagogique, pas une
aide à la triche.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

#: Genres d'items d'épreuve.
#:
#: - `choix` : question fermée, corrigée par la clé du serveur ;
#: - `ouverte` : question à réponse libre, corrigée par couverture de thèmes ;
#: - `tache` : tâche technique, corrigée par critères vérifiables ;
#: - `exigence` : section de dossier professionnel ;
#: - `entretien` : question d'entretien de soutenance.
GENRE_CHOIX = "choix"
GENRE_OUVERTE = "ouverte"
GENRE_TACHE = "tache"
GENRE_EXIGENCE = "exigence"
GENRE_ENTRETIEN = "entretien"

#: Genres sur lesquels l'agent peut composer une situation et un corrigé.
#:
#: Une question à choix en est exclue : nommer le contexte d'une question
#: fermée revient, trop souvent, à nommer la bonne réponse.
GENRES_COMPOSABLES = (GENRE_OUVERTE, GENRE_TACHE, GENRE_EXIGENCE, GENRE_ENTRETIEN)

#: Types de question fermés du test de connaissances.
TYPES_FERMES = ("QCM", "MULTI", "TRUE_FALSE", "SCENARIO")


class ExamenInvalide(Exception):
    """La composition proposée par l'agent ne tient pas les invariants.

    Le code est stable : il est journalisé et renvoyé à l'interface, sans
    aucun contenu de la composition. L'épreuve **déterministe** reste alors
    exactement ce qu'elle était.
    """

    #: Code stable de la cause du refus.
    code: str = "COMPOSITION_REFUSEE"

    def __init__(self, message: str, *, code: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class ItemExamen:
    """Un item d'épreuve, vu par l'agent.

    L'item porte **ce que le collaborateur doit faire**, jamais ce qui
    permet de le noter. Un item fermé n'est pas transmis : il n'a rien à
    recevoir du modèle, et le montrer exposerait la clé.
    """

    #: Identifiant de l'item dans le document d'épreuve. Il doit être
    #: repris tel quel dans la composition de l'agent.
    id: str
    #: Genre de l'item.
    genre: str
    #: Ce que le collaborateur est invité à faire.
    intitule: str
    #: Thème professionnel dans lequel l'item s'inscrit.
    theme: str


def _sections_questions(document: dict[str, Any]) -> list[tuple[str, str, str, str]]:
    """Items des questions du test de connaissances.

    Chaque entrée porte : le chemin de l'item, son genre, son intitulé et
    son thème.
    """
    items: list[tuple[str, str, str, str]] = []
    for index_section, section in enumerate(document.get("sections", [])):
        for index_question, question in enumerate(section.get("questions", [])):
            genre = GENRE_CHOIX if question.get("type") in TYPES_FERMES else GENRE_OUVERTE
            chemin = f"sections.{index_section}.questions.{index_question}"
            items.append(
                (
                    chemin,
                    genre,
                    str(question.get("prompt") or ""),
                    str(question.get("theme") or ""),
                )
            )
    return items


def _taches(document: dict[str, Any]) -> list[tuple[str, str, str, str]]:
    """Items des tâches de l'épreuve technique."""
    return [
        (
            f"tasks.{index}",
            GENRE_TACHE,
            str(task.get("brief") or task.get("title") or ""),
            str(task.get("title") or ""),
        )
        for index, task in enumerate(document.get("tasks", []))
    ]


def _questions(document: dict[str, Any]) -> list[tuple[str, str, str, str]]:
    """Items des questions libres (analyse de cas, soutenance)."""
    return [
        (
            f"questions.{index}",
            GENRE_OUVERTE,
            str(question.get("prompt") or ""),
            str(question.get("theme") or ""),
        )
        for index, question in enumerate(document.get("questions", []))
    ]


def _exigences(document: dict[str, Any]) -> list[tuple[str, str, str, str]]:
    """Items des exigences du dossier professionnel.

    Seuls le **libellé** de l'exigence est transmis : sa description porte
    les mots-clés de correction, et elle reste au serveur.
    """
    return [
        (
            f"requirements.{index}",
            GENRE_EXIGENCE,
            str(requirement.get("label") or ""),
            str(requirement.get("label") or ""),
        )
        for index, requirement in enumerate(document.get("requirements", []))
    ]


def _questions_entretien(document: dict[str, Any]) -> list[tuple[str, str, str, str]]:
    """Items des questions d'entretien de vérification du dossier."""
    return [
        (
            f"defenseQuestions.{index}",
            GENRE_ENTRETIEN,
            str(question.get("prompt") or ""),
            str(question.get("theme") or ""),
        )
        for index, question in enumerate(document.get("defenseQuestions", []))
    ]


def items_du_document(document: dict[str, Any]) -> list[ItemExamen]:
    """Tous les items de l'épreuve, dans l'ordre du document.

    L'ordre est celui du serveur : l'agent ne réordonne rien, il ne fait
    que composer chaque item.
    """
    elements = [
        *_sections_questions(document),
        *_taches(document),
        *_questions(document),
        *_exigences(document),
        *_questions_entretien(document),
    ]
    return [
        ItemExamen(id=chemin, genre=genre, intitule=intitule, theme=theme)
        for chemin, genre, intitule, theme in elements
    ]


def catalogue_composable(document: dict[str, Any]) -> list[ItemExamen]:
    """Items que l'agent peut composer : les questions ouvertes, seulement.

    Une question fermée est **exclue** : sa clé de correction serait
    exposée par la seule rédaction d'un contexte, et l'épreuve perdrait sa
    valeur avant même la passation.
    """
    return [item for item in items_du_document(document) if item.genre in GENRES_COMPOSABLES]


def valider_composition(
    composition: dict[str, Any],
    catalogue: list[ItemExamen],
) -> list[dict[str, Any]]:
    """Vérifie la composition proposée par l'agent.

    Quatre règles, appliquées dans l'ordre :

    1. chaque item du catalogue est composé **exactement une fois** — ni
       absent, ni inventé, ni dupliqué ;
    2. chaque item porte une **situation** ;
    3. chaque item porte une **réponse attendue** ;
    4. chaque item porte une **justification**.

    Lève `ExamenInvalide` au premier manquement : une composition invalide
    n'atteint jamais l'épreuve, et l'épreuve déterministe reste en place.
    """
    composes = list(composition.get("items") or [])
    if not composes:
        raise ExamenInvalide(
            "La composition proposée ne contient aucun item.",
            code="COMPOSITION_VIDE",
        )

    connus = {item.id for item in catalogue}
    vus: dict[str, int] = {}
    for element in composes:
        identifiant = str(element.get("element") or "")
        if identifiant not in connus:
            raise ExamenInvalide(
                "La composition cite un item que le serveur n'a pas proposé.",
                code="ELEMENT_INCONNU",
            )
        vus[identifiant] = vus.get(identifiant, 0) + 1
        if vus[identifiant] > 1:
            raise ExamenInvalide(
                "La composition cite deux fois le même item.",
                code="ELEMENT_DOUBLONE",
            )

    manquants = [item.id for item in catalogue if item.id not in vus]
    if manquants:
        raise ExamenInvalide(
            "La composition ne couvre pas tous les items proposés par le serveur.",
            code="ELEMENT_MANQUANT",
        )

    for element in composes:
        if not str(element.get("situation") or "").strip():
            raise ExamenInvalide(
                "Un item composé ne porte pas de mise en situation.",
                code="SITUATION_MANQUANTE",
            )
        if not str(element.get("reponse_attendue") or "").strip():
            raise ExamenInvalide(
                "Un item composé ne porte pas de réponse attendue.",
                code="REPONSE_MANQUANTE",
            )
        if not str(element.get("justification") or "").strip():
            raise ExamenInvalide(
                "Un item composé ne porte pas de justification.",
                code="JUSTIFICATION_MANQUANTE",
            )

    return composes


def _chemin_existant(
    document: dict[str, Any], chemin: str
) -> tuple[dict[str, Any] | list[Any], str] | None:
    """Container et clé de l'item désigné par son chemin.

    Le container peut être une **liste** : le chemin d'un item peut pointer
    un élément d'un tableau (`tasks.0`). Les appelants traitent les deux
    formes explicitement.
    """
    parties = chemin.split(".")
    container: Any = document
    for partie in parties[:-1]:
        if isinstance(container, list):
            try:
                container = container[int(partie)]
            except (ValueError, IndexError):
                return None
        elif isinstance(container, dict):
            if partie not in container:
                return None
            container = container[partie]
        else:
            return None
    if not isinstance(container, (dict, list)):
        return None
    return container, parties[-1]


def assembler_document(
    document: dict[str, Any],
    composition: list[dict[str, Any]],
    *,
    origine: str,
    modele: str | None = None,
    genere_le: str | None = None,
) -> dict[str, Any]:
    """Assemble l'épreuve finale : barème du serveur, contenu de l'agent.

    Le document d'origine n'est **jamais** modifié sur place : l'assemblage
    travaille sur une copie, et **chaque champ de barème est repris tel
    quel** du document du serveur. Seuls deux champs sont ajoutés à chaque
    item composé : `situation` (affichée avant la question) et `corrige`
    (divulgué après la correction).
    """
    nouveau: dict[str, Any] = {}
    for cle, valeur in document.items():
        if cle in ("origin", "originLabel", "generatedAt"):
            continue
        if isinstance(valeur, list):
            nouveau[cle] = [
                dict(element) if isinstance(element, dict) else element for element in valeur
            ]
        elif isinstance(valeur, dict):
            nouveau[cle] = {
                sous: dict(element) if isinstance(element, dict) else element
                for sous, element in valeur.items()
            }
        else:
            nouveau[cle] = valeur

    par_id = {str(element.get("element") or ""): element for element in composition}
    for item in items_du_document(document):
        element = par_id.get(item.id)
        if element is None:
            continue
        cible = _chemin_existant(nouveau, item.id)
        if cible is None:
            continue
        container, cle = cible
        if isinstance(container, list):
            index = int(cle)
            if not isinstance(container[index], dict):
                continue
            element_cible = container[index]
        else:
            element_cible = container.get(cle)
            if not isinstance(element_cible, dict):
                continue
        element_cible["situation"] = str(element.get("situation") or "")
        element_cible["corrige"] = {
            "reponseAttendue": str(element.get("reponse_attendue") or ""),
            "justification": str(element.get("justification") or ""),
        }

    nouveau["origin"] = origine
    nouveau["originLabel"] = (
        f"Épreuve composée par le modèle {modele}" if modele else "Épreuve composée par un agent"
    )
    if genere_le:
        nouveau["generatedAt"] = genere_le
    return nouveau


def corriges_du_document(document: dict[str, Any]) -> list[dict[str, Any]]:
    """Corrigés de l'épreuve, pour le rapport de correction.

    Le corrigé n'est lu qu'**après** la correction : c'est un retour
    pédagogique. Il ne contient aucun élément de barème.
    """
    corriges: list[dict[str, Any]] = []
    for item in items_du_document(document):
        element = _element_du_document(document, item.id)
        if element is None:
            continue
        corrige = element.get("corrige")
        if not isinstance(corrige, dict):
            continue
        corriges.append(
            {
                "id": item.id,
                "label": element.get("prompt")
                or element.get("brief")
                or element.get("label")
                or item.id,
                "reponseAttendue": str(corrige.get("reponseAttendue") or ""),
                "justification": str(corrige.get("justification") or ""),
            }
        )
    return corriges


def _element_du_document(document: dict[str, Any], chemin: str) -> dict[str, Any] | None:
    """Élément du document désigné par son chemin."""
    cible = _chemin_existant(document, chemin)
    if cible is None:
        return None
    container, cle = cible
    if isinstance(container, list):
        try:
            element = container[int(cle)]
        except (ValueError, IndexError):
            return None
    else:
        element = container.get(cle)
    return element if isinstance(element, dict) else None
