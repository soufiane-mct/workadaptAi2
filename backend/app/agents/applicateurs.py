"""Applicateurs : le pont entre un artefact d'agent et le domaine métier.

Le worker produit un artefact validé. Il ne sait pas ce qu'on en fait :
un curriculum doit **remplacer** un parcours, une extraction doit
**alimenter** une fiche. C'est le domaine qui sait.

Ce module tient la table de ces ponts :

- un agent **sans** applicateur laisse son artefact dans la file — c'est le
  cas de la lecture de document et de la relance d'entretien, dont le
  contenu est lu à la demande ;
- un agent **avec** applicateur voit son artefact appliqué au domaine, dans
  la **même** transaction que le traitement du travail : soit l'artefact
  est valide et le domaine est mis à jour, soit rien ne change.

L'applicateur ne décide de rien que le serveur n'ait pas déjà décidé : il
applique un contenu déjà validé par le schéma strict et par les invariants
du domaine.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from typing import Any

from sqlalchemy.orm import Session

#: Signature d'un applicateur : session, travail, contenu validé, exécution.
Applicateur = Callable[[Session, Any, dict[str, Any], uuid.UUID], None]

#: Signature d'un gestionnaire d'incident : session, travail, code d'erreur.
#:
#: Un incident, c'est l'impossibilité pour l'agent de produire son contenu :
#: appel refusé, sortie non conforme, quota atteint, accord retiré. Le
#: domaine doit alors **répondre** : une épreuve dont l'agent n'a rien
#: produit reste une épreuve, et elle doit être servie quand même.
Incident = Callable[[Session, Any, str], None]

#: Applicateurs enregistrés, par nom d'agent.
_APPLICATEURS: dict[str, Applicateur] = {}

#: Gestionnaires d'incident enregistrés, par nom d'agent.
_INCIDENTS: dict[str, Incident] = {}


class ApplicationRefusee(Exception):
    """Le domaine refuse le contenu produit par un agent.

    Le contenu a passé le schéma strict, mais il ne tient pas les
    invariants du domaine : un curriculum trop court, une ancre inconnue,
    une raison manquante…

    Le code est stable : il est journalisé et renvoyé à l'interface, sans
    aucun contenu du plan. Le domaine n'est **pas** modifié : le parcours
    déterministe reste en place.
    """

    #: Code stable de la cause du refus.
    code: str = "APPLICATION_REFUSEE"

    def __init__(self, message: str, *, code: str) -> None:
        super().__init__(message)
        self.code = code


def enregistrer(nom_agent: str, applicateur: Applicateur) -> None:
    """Enregistre l'applicateur d'un agent.

    Un agent ne peut avoir qu'un applicateur : en enregistrer un second
    pour le même agent serait une erreur de conception, pas un choix.
    """
    if nom_agent in _APPLICATEURS:
        raise ValueError(f"L'agent « {nom_agent} » a déjà un applicateur.")
    _APPLICATEURS[nom_agent] = applicateur


def obtenir(nom_agent: str) -> Applicateur | None:
    """Applicateur d'un agent, s'il en a un."""
    return _APPLICATEURS.get(nom_agent)


def enregistrer_incident(nom_agent: str, incident: Incident) -> None:
    """Enregistre le gestionnaire d'incident d'un agent.

    Il est appelé quand l'agent **n'a rien produit** : appel refusé, sortie
    non conforme, quota atteint, accord retiré. Le domaine doit alors se
    débrouiller sans le contenu de l'agent — et le faire **explicitement**,
    jamais en silence.
    """
    if nom_agent in _INCIDENTS:
        raise ValueError(f"L'agent « {nom_agent} » a déjà un gestionnaire d'incident.")
    _INCIDENTS[nom_agent] = incident


def obtenir_incident(nom_agent: str) -> Incident | None:
    """Gestionnaire d'incident d'un agent, s'il en a un."""
    return _INCIDENTS.get(nom_agent)


def noms() -> list[str]:
    """Agents qui possèdent un applicateur."""
    return sorted(_APPLICATEURS)


def charger() -> None:
    """Charge les modules d'agents qui enregistrent un applicateur.

    L'import est **local** : un module d'agent dépend du worker pour le
    dépôt des travaux, et le worker dépend de ce registre — un import au
    niveau du module créerait un cycle.
    """
    from app.agents import (  # noqa: F401  (enregistrent l'applicateur)
        analyst,
        certifier,
        examiner,
        formateur,
        relecteur,
        trainer,
        tuteur,
        veille_metier,
        watch,
    )
