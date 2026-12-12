"""Agents du produit : lecture de document et relance d'entretien.

Ce paquet regroupe les agents **câblés sur une fonctionnalité**. Un agent
y est un morceau de logique d'orchestration : il prépare une charge utile
minimisée, dépose un travail dans la file, puis relit le résultat. Il ne
contient jamais d'appel HTTP ni d'appel direct à un modèle : le worker
est le seul composant autorisé à sortir.

Deux agents, pour deux usages :

- `cv_reader` — lecture factuelle d'un document professionnel ;
- `interviewer` — relance contextuelle d'une réponse d'entretien.

Les deux partagent le même socle (`app.agents.base`) : statut visible,
source jamais modifiée, artefact validé comme seule sortie.
"""

from __future__ import annotations

from app.agents.base import (
    ResultatAgent,
    StatutAgent,
    artefact_de,
    dernier_travail,
    resultat_de,
    statut_de,
)

__all__ = [
    "ResultatAgent",
    "StatutAgent",
    "artefact_de",
    "dernier_travail",
    "resultat_de",
    "statut_de",
]
