"""Vérification des citations : le serveur est l'autorité de la source.

Un agent produit une **citation** : un fragment du document, et un numéro
de ligne. Le numéro de ligne annoncé par le modèle n'est **pas** une
preuve : un agent peut se tromper de ligne, ou recopier une ligne
approchante. Le serveur doit pouvoir retrouver la citation dans le
document d'origine, ligne par ligne.

Ce module ferme cette porte :

1. la charge utile peut transporter les lignes source, avec leur
   **numéro absolu** (`document.lignes[].numero`) ;
2. chaque citation produite est cherchée **verbatim** dans ces lignes ;
3. le numéro de ligne est **recalculé par le serveur** à partir du
   résultat de cette recherche — le numéro annoncé par le modèle est
   remplacé, jamais recopié ;
4. une citation introuvable fait rejeter **toute** la sortie : un agent
   qui cite une source absente n'a pas produit un fait, il a produit une
   invention.

Sans ligne source dans la charge utile, la vérification est **désactivée**
et le contrôle se limite à la présence d'une citation : c'est le cas des
agents dont la production ne référence pas un document (veille, plan de
formation), et ce comportement est explicite dans le code.
"""

from __future__ import annotations

import re
from typing import Any

from app.services.llm.base import SortieInvalide

#: Clés possibles sous lesquelles la charge utile porte les lignes source.
#: La forme canonique est `document.lignes` ; `lignes` est acceptée pour
#: les agents dont le document est la racine du payload.
CLES_LIGNES = (("document", "lignes"), ("lignes",))

#: Espaces de toute sorte : une citation peut differer du texte source
#: par un simple retour a la ligne ou une indentation.
_ESPACE = re.compile(r"\s+")


def _normaliser(texte: str) -> str:
    """Réduit un texte à sa forme comparable (espaces unifiés)."""
    return _ESPACE.sub(" ", texte or "").strip()


def lignes_source(payload: dict[str, Any]) -> list[tuple[int, str]]:
    """Lignes source du payload, sous forme `(numéro absolu, texte)`.

    Renvoie une liste vide si la charge utile ne transporte pas de
    lignes source : l'agent appelé ne travaille alors pas sur un
    document, et la vérification des citations ne s'applique pas.
    """
    for chemin in CLES_LIGNES:
        courant: Any = payload
        for cle in chemin:
            if not isinstance(courant, dict):
                courant = None
                break
            courant = courant.get(cle)
        if not isinstance(courant, list):
            continue

        lignes: list[tuple[int, str]] = []
        for entree in courant:
            if not isinstance(entree, dict):
                continue
            numero = entree.get("numero")
            texte = entree.get("texte")
            if not isinstance(numero, int) or not isinstance(texte, str):
                continue
            lignes.append((numero, texte))
        if lignes:
            return lignes
    return []


def _trouver_ligne(citation: str, lignes: list[tuple[int, str]]) -> int | None:
    """Numéro de ligne où la citation se trouve **verbatim**.

    La citation doit apparaître dans une ligne source. On compare les
    textes normalisés (espaces unifiés) : une citation qui recopie la
    ligne avec une indentation différente reste retrouvable, mais une
    citation reformulée ne l'est pas — et doit donc être rejetée.
    """
    cible = _normaliser(citation)
    if not cible:
        return None

    for numero, texte in lignes:
        if cible in _normaliser(texte):
            return numero
    return None


def verifier_et_corriger(
    charge: dict[str, Any],
    payload: dict[str, Any],
) -> dict[str, Any]:
    """Vérifie les citations et recalcule les numéros de ligne.

    La charge est modifiée sur place et renvoyée. Une citation
    introuvable dans le document source lève `SortieInvalide` : la sortie
    entière est rejetée, jamais stockée.
    """
    lignes = lignes_source(payload)
    if not lignes:
        # Aucun document source : la vérification des citations n'a pas
        # d'objet. Le contrôle de présence reste fait par l'appelant.
        return charge

    for nom, elements in charge.items():
        if not isinstance(elements, list):
            continue
        for element in elements:
            if not isinstance(element, dict):
                continue
            citation = str(element.get("citation") or "")
            numero = _trouver_ligne(citation, lignes)
            if numero is None:
                raise SortieInvalide(
                    f"Un élément de « {nom} » cite une source introuvable "
                    "dans le document : la sortie est rejetée."
                )
            # Le numéro de ligne est une **décision du serveur** : il est
            # recalculé à partir de la source, jamais recopié du modèle.
            element["ligne"] = numero

    return charge
