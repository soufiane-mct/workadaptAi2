"""Correction des drills de formation : le barème reste côté serveur.

Avant cette brique, le curriculum servi au navigateur portait `correctIndexes`
et `explanation` : le collaborateur lisait la bonne réponse **et** son
explication avant de répondre, puis le score était calculé dans le
navigateur. Aucun score de drill n'était donc une preuve, et aucun certificat
ne pouvait reposer dessus.

Ici :

- `sans_bareme` produit la **copie publique** du curriculum, sans clé de
  correction : c'est elle qui part dans la réponse HTTP du programme ;
- `score_deck` corrige les réponses d'un deck à partir du barème **conservé
  en base** et renvoie un verdict par question.

Le barème ne quitte le serveur qu'**après** la soumission des réponses, dans
le verdict de correction : c'est le retour de correction, pas une fuite.

Deux règles de correction, identiques à celles du client d'avant (qui les
appliquait seul, donc falsifiables) :

- une question à réponse unique est juste si l'index choisi est l'index
  attendu ; une question à choix multiples est juste si **exactement** les
  index attendus ont été choisis ;
- une question sans barème (question libre) n'est pas auto-correctable :
  elle sort du calcul de la maîtrise, faute de quoi aucun deck ne pourrait
  jamais atteindre 100 %.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

#: Champs qui portent le barème d'une question de drill.
CHAMPS_BAREME = ("correctIndexes", "explanation")

#: Seuil de maîtrise par défaut, quand le curriculum n'en porte pas.
SEUIL_DEFAUT = 80


class DeckIntrouvable(Exception):
    """Le deck visé n'existe pas dans le parcours."""


@dataclass(frozen=True)
class ResultatQuestion:
    """Verdict de correction d'une question de drill."""

    id: str
    correct: bool
    answered: bool
    gradable: bool
    picked: list[int]
    correct_indexes: list[int]
    explanation: str

    def as_dict(self) -> dict[str, Any]:
        """Forme conservée en base et renvoyée au frontend."""
        return {
            "id": self.id,
            "correct": self.correct,
            "answered": self.answered,
            "gradable": self.gradable,
            "picked": list(self.picked),
            "correctIndexes": list(self.correct_indexes),
            "explanation": self.explanation,
        }


@dataclass(frozen=True)
class VerdictDeck:
    """Verdict de correction d'un deck de drills."""

    deck_id: str
    score: int
    threshold: int
    passed: bool
    answered: int
    total: int
    results: list[ResultatQuestion] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        """Forme conservée en base et renvoyée au frontend."""
        return {
            "deckId": self.deck_id,
            "score": self.score,
            "threshold": self.threshold,
            "passed": self.passed,
            "answered": self.answered,
            "total": self.total,
            "results": [resultat.as_dict() for resultat in self.results],
        }


def _est_question(valeur: Mapping[str, Any]) -> bool:
    """Un objet de question : un énoncé et ses options."""
    return "prompt" in valeur and "options" in valeur


def _copie_sans_bareme(valeur: Any) -> Any:
    """Copie récursive, dépourvue des clés de correction."""
    if isinstance(valeur, dict):
        copie: dict[str, Any] = {}
        for cle, item in valeur.items():
            # `correctIndexes` n'a qu'une signification : le barème.
            if cle == "correctIndexes":
                continue
            # `explanation` n'est retiré que sur une question : ailleurs, le
            # mot peut désigner autre chose (niveaux d'explication, par exemple).
            if cle == "explanation" and _est_question(valeur):
                continue
            copie[cle] = _copie_sans_bareme(item)
        return copie
    if isinstance(valeur, list):
        return [_copie_sans_bareme(item) for item in valeur]
    return valeur


def sans_bareme(contenu: Mapping[str, Any]) -> dict[str, Any]:
    """Copie publique du curriculum, sans aucune clé de correction.

    Le correcteur travaille sur le curriculum **conservé en base**, jamais sur
    cette copie : la correction reste inchangée, seule la fuite disparaît.
    """
    return _copie_sans_bareme(contenu)


def decks(contenu: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Decks de drills du parcours interactif."""
    brut = contenu.get("drillSets")
    if not isinstance(brut, list):
        return []
    return [dict(item) for item in brut if isinstance(item, dict)]


def deck(contenu: Mapping[str, Any], deck_id: str) -> dict[str, Any] | None:
    """Deck visé dans le curriculum, ou `None` s'il n'existe pas."""
    for item in decks(contenu):
        if str(item.get("id")) == str(deck_id):
            return item
    return None


def _indexes_choisis(question: Mapping[str, Any], reponses: Mapping[str, Any]) -> list[int]:
    """Index retenus par le collaborateur pour une question, sans doublon."""
    brut = reponses.get(str(question.get("id")))
    if not isinstance(brut, Sequence) or isinstance(brut, (str, bytes)):
        return []
    options = question.get("options")
    maximum = len(options) if isinstance(options, list) else 0
    retenus: set[int] = set()
    for valeur in brut:
        if isinstance(valeur, bool) or not isinstance(valeur, int):
            continue
        if 0 <= valeur < maximum:
            retenus.add(valeur)
    return sorted(retenus)


def score_deck(
    contenu: Mapping[str, Any],
    deck_id: str,
    reponses: Mapping[str, Any],
) -> VerdictDeck:
    """Corrige les réponses d'un deck et renvoie son verdict.

    `reponses` associe l'identifiant d'une question aux index choisis. Le
    barème utilisé est celui du curriculum **conservé en base**.
    """
    cible = deck(contenu, deck_id)
    if cible is None:
        raise DeckIntrouvable()

    seuil = int(cible.get("masteryThreshold") or SEUIL_DEFAUT)
    questions = cible.get("drills")
    if not isinstance(questions, list):
        questions = []

    resultats: list[ResultatQuestion] = []
    gradables = 0
    repondues = 0
    justes = 0

    for question in questions:
        if not isinstance(question, dict):
            continue
        identifiant = str(question.get("id"))
        attendus = sorted(
            {
                int(valeur)
                for valeur in (question.get("correctIndexes") or [])
                if isinstance(valeur, int) and not isinstance(valeur, bool)
            }
        )
        gradable = bool(attendus)
        choisi = _indexes_choisis(question, reponses)
        answered = bool(choisi) or (not gradable and identifiant in reponses)
        correct = gradable and choisi == attendus

        if gradable:
            gradables += 1
            if answered:
                repondues += 1
            if correct:
                justes += 1

        resultats.append(
            ResultatQuestion(
                id=identifiant,
                correct=correct,
                answered=answered,
                gradable=gradable,
                picked=choisi,
                correct_indexes=attendus,
                explanation=str(question.get("explanation") or ""),
            )
        )

    score = round(justes / gradables * 100) if gradables else 0
    complete = gradables > 0 and repondues == gradables
    return VerdictDeck(
        deck_id=str(deck_id),
        score=score,
        threshold=seuil,
        passed=complete and score >= seuil,
        answered=repondues,
        total=gradables,
        results=resultats,
    )


def resultat_conserve(
    notes: Mapping[str, Any] | None,
    deck_id: str,
) -> dict[str, Any] | None:
    """Dernier verdict de correction conservé pour un deck, s'il existe."""
    if not isinstance(notes, Mapping):
        return None
    resultats = notes.get("drillResults")
    if not isinstance(resultats, Mapping):
        return None
    verdict = resultats.get(str(deck_id))
    if not isinstance(verdict, Mapping):
        return None
    return dict(verdict)
