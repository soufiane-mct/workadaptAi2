"""Catalogue versionné des outils : correspondance explicite vers les compétences.

Avant ce module, la correspondance outil → compétence était une constante
Python de 27 entrées. Deux conséquences ont été constatées pendant la
recette réelle :

- la forme « CI/CD » — 14 occurrences dans le cahier des charges d'un
  collaborateur réel — ne correspondait à aucune clé : le document citait
  l'outil et le serveur l'ignorait ;
- six outils fréquemment cités (VS Code, Chrome, Terminal, n8n, PostgreSQL,
  Spring Boot) ne mappaient vers aucune compétence, sans que rien ne dise
  qu'ils étaient connus.

Ce module remplace la constante par un **fichier versionné**,
`app/data/outils.json`, chargé une seule fois par processus. Il distingue
deux familles, et jamais une seule :

- `suivies` : l'outil est explicitement rattaché à une compétence suivie
  (Docker, CI/CD, Git, Angular, Tests, Kubernetes) ;
- `catalogue` : l'outil est **connu du produit**, mais aucune compétence
  suivie ne lui correspond. Il est alors tracé comme **proposition de
  catalogue**, à revoir humainement — jamais rattaché par approximation à
  une compétence qui « ressemble ».

La règle reste inchangée : une correspondance implicite resterait une
supposition, et une supposition ne peut pas créer un niveau.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from types import MappingProxyType
from typing import Any

#: Fichier de catalogue, versionné avec le code.
CHEMIN = Path(__file__).resolve().parent.parent / "data" / "outils.json"


class CatalogueInvalide(Exception):
    """Le catalogue des outils est illisible ou incohérent."""


@dataclass(frozen=True)
class Proposition:
    """Outil connu du produit, sans compétence suivie correspondante.

    C'est une **proposition**, jamais une compétence : elle n'est publiée
    qu'après revue humaine, et elle ne modifie aucun niveau.
    """

    terme: str
    libelle: str
    famille: str


def _lire() -> dict[str, Any]:
    """Charge et valide le catalogue depuis le disque."""
    try:
        brut = json.loads(CHEMIN.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as erreur:
        raise CatalogueInvalide(
            f"Le catalogue des outils n'a pas pu être lu : {CHEMIN.name}."
        ) from erreur
    if not isinstance(brut, dict):
        raise CatalogueInvalide("Le catalogue des outils doit être un objet JSON.")
    for cle in ("version", "suivies", "catalogue"):
        if cle not in brut:
            raise CatalogueInvalide(f"Le catalogue des outils est incomplet : « {cle} » absent.")
    return brut


@lru_cache(maxsize=1)
def _catalogue() -> Mapping[str, Any]:
    return MappingProxyType(_lire())


@lru_cache(maxsize=1)
def correspondances() -> Mapping[str, str]:
    """Correspondances explicites outil → compétence suivie.

    La table est en lecture seule : elle est lue par l'analyse, la
    collecte et la lecture de CV, et aucune de ces voies ne doit pouvoir
    la modifier à l'exécution.
    """
    table: dict[str, str] = {}
    for terme, code in _catalogue()["suivies"].items():
        cle = str(terme).strip().lower()
        valeur = str(code).strip().lower()
        if not cle or not valeur:
            raise CatalogueInvalide(
                "Le catalogue des outils contient une correspondance vide."
            )
        table[cle] = valeur
    return MappingProxyType(table)


@lru_cache(maxsize=1)
def propositions() -> Mapping[str, Proposition]:
    """Outils connus du produit, sans compétence suivie correspondante."""
    table: dict[str, Proposition] = {}
    for terme, details in _catalogue()["catalogue"].items():
        cle = str(terme).strip().lower()
        if not cle:
            raise CatalogueInvalide(
                "Le catalogue des outils contient une proposition sans terme."
            )
        libelle = str((details or {}).get("libelle") or cle)
        famille = str((details or {}).get("famille") or "Autre")
        table[cle] = Proposition(terme=cle, libelle=libelle, famille=famille)
    return MappingProxyType(table)


def version() -> str:
    """Version du catalogue lu."""
    return str(_catalogue()["version"])


def mis_a_jour_le() -> str:
    """Date de dernière mise à jour déclarée dans le catalogue."""
    return str(_catalogue().get("updatedAt") or "")


def code_pour(outil: str) -> str | None:
    """Compétence suivie correspondant à un outil, ou `None`.

    La recherche est **exacte** sur le terme normalisé : « CI/CD », « CICD »
    et « CI CD » sont trois écritures distinctes du catalogue, toutes
    explicitement rattachées à la compétence CI/CD.
    """
    nom = (outil or "").strip().lower()
    if not nom:
        return None
    return correspondances().get(nom)


def proposition_pour(outil: str) -> Proposition | None:
    """Proposition de catalogue correspondant à un outil, ou `None`."""
    nom = (outil or "").strip().lower()
    if not nom:
        return None
    return propositions().get(nom)


def est_outil_catalogue(outil: str) -> bool:
    """Vrai si l'outil est connu du produit, suivi ou en proposition."""
    nom = (outil or "").strip().lower()
    if not nom:
        return False
    return nom in correspondances() or nom in propositions()
