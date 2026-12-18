"""Conservation des données : ce qui doit disparaître, et quand.

Une politique de conservation qui n'est pas appliquée est une déclaration
sans valeur. Ce service applique donc, chaque jour, les durées annoncées
dans `POLITIQUE_DE_CONSERVATION.md`.

Trois principes gouvernent ce qui est effacé :

1. **Rien qui porte une preuve** n'est effacé par l'automatique. Les
   niveaux vérifiés, l'historique de formation et d'évaluation, les
   certificats, les remédiations et le journal d'audit restent : ils
   portent une trace de décision, et une trace de décision se conserve.
2. **Les données brutes** sont effacées. Ce sont les faits observés sur le
   poste : leur valeur décroît avec le temps, leur volume croît sans
   limite, et ils portent le plus de données personnelles.
3. **La purge est tracée**. Elle écrit une entrée d'audit par entreprise
   concernée, avec le nombre de lignes retirées par catégorie : on peut
   donc vérifier ce qui a disparu, et quand.

La purge est faite **entreprise par entreprise**, pas en bloc : les
compteurs d'audit sont alors exacts, et une entreprise ne peut jamais voir
les lignes d'une autre disparaître de son propre relevé.

Le service ne décide **rien** sur le fond : les durées viennent de la
configuration, et l'exploitant peut les changer par installation.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import and_, delete, func, or_, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.tenant import contexte_organization, portee_plateforme
from app.models import (
    AgentArtifact,
    CollectionEvent,
    CollectionRun,
    Evidence,
    Organization,
    RefreshToken,
)
from app.models.enums import CollectionSource
from app.services.audit import journaliser

#: Acteur porté par les entrées d'audit de la purge automatique.
ACTEUR = "Conservation automatique"

#: Action portée par les entrées d'audit de la purge automatique.
ACTION = "Purge de conservation"


@dataclass
class RapportRetention:
    """Ce que la purge a retiré, par catégorie."""

    evenements_supprimes: int = 0
    executions_supprimes: int = 0
    preuves_supprimes: int = 0
    jetons_supprimes: int = 0
    productions_supprimes: int = 0

    @property
    def total(self) -> int:
        """Nombre total de lignes retirées."""
        return (
            self.evenements_supprimes
            + self.executions_supprimes
            + self.preuves_supprimes
            + self.jetons_supprimes
            + self.productions_supprimes
        )

    def resume(self) -> str:
        """Résumé lisible, destiné au journal d'audit."""
        return (
            f"{self.evenements_supprimes} evenement(s) de collecte, "
            f"{self.executions_supprimes} execution(s), "
            f"{self.preuves_supprimes} preuve(s), "
            f"{self.jetons_supprimes} jeton(s) de session, "
            f"{self.productions_supprimes} production(s) d'agent."
        )

    def vide(self) -> bool:
        """Vrai si rien n'a été retiré."""
        return self.total == 0


@dataclass
class RapportParEntreprise:
    """Rapport de purge, par entreprise."""

    rapports: dict[str, RapportRetention] = field(default_factory=dict)

    @property
    def total(self) -> int:
        """Nombre total de lignes retirées, toutes entreprises confondues."""
        return sum(rapport.total for rapport in self.rapports.values())

    def resume(self) -> str:
        """Résumé lisible, destiné aux journaux applicatifs."""
        return f"{len(self.rapports)} entreprise(s) concernee(s), {self.total} ligne(s) retiree(s)."


def _seuil(jours: int, maintenant: datetime) -> datetime:
    """Date limite d'une catégorie, calculée depuis maintenant."""
    return maintenant - timedelta(days=jours)


def _supprimer(session: Session, instruction: Any) -> int:
    """Exécute une suppression et renvoie le nombre de lignes retirées."""
    resultat = session.execute(instruction)
    return int(resultat.rowcount or 0)  # type: ignore[attr-defined]


def _purger_entreprise(
    session: Session,
    organisation: uuid.UUID,
    *,
    maintenant: datetime,
    seuil_collecte: datetime,
    seuil_agents: datetime,
    seuil_jetons: datetime,
) -> RapportRetention:
    """Applique les durées de conservation pour **une** entreprise.

    Le comptage est donc exact : il n'y a pas de total global partagé
    entre les entreprises, et une purge ne peut pas attribuer les lignes
    d'une autre à celle-ci.
    """
    rapport = RapportRetention()

    evenements = delete(CollectionEvent).where(
        CollectionEvent.organization_id == organisation,
        CollectionEvent.occurred_at < seuil_collecte,
        CollectionEvent.source == CollectionSource.COLLECTOR,
    )
    executions = delete(CollectionRun).where(
        CollectionRun.organization_id == organisation,
        CollectionRun.started_at < seuil_collecte,
    )
    preuves = delete(Evidence).where(
        Evidence.organization_id == organisation,
        Evidence.observed_at < seuil_collecte,
        Evidence.source == CollectionSource.COLLECTOR,
    )
    # Un jeton de session est conservé après sa révocation ou son
    # expiration : la trace sert encore pendant la durée de conservation,
    # pour répondre à la question « cette session a-t-elle été révoquée ? ».
    jetons = delete(RefreshToken).where(
        RefreshToken.organization_id == organisation,
        or_(
            and_(
                RefreshToken.revoked_at.isnot(None),
                RefreshToken.revoked_at < seuil_jetons,
            ),
            and_(
                RefreshToken.revoked_at.is_(None),
                RefreshToken.expires_at < seuil_jetons,
            ),
        ),
    )
    productions = delete(AgentArtifact).where(
        AgentArtifact.organization_id == organisation,
        AgentArtifact.created_at < seuil_agents,
    )

    rapport.evenements_supprimes = _supprimer(session, evenements)
    rapport.executions_supprimes = _supprimer(session, executions)
    rapport.preuves_supprimes = _supprimer(session, preuves)
    rapport.jetons_supprimes = _supprimer(session, jetons)
    rapport.productions_supprimes = _supprimer(session, productions)

    return rapport


def purger(
    session: Session,
    *,
    maintenant: datetime | None = None,
    organisation: uuid.UUID | None = None,
) -> RapportParEntreprise:
    """Applique les durées de conservation et journalise ce qu'elle retire.

    `organisation` permet de ne purger qu'une entreprise : c'est le mode
    utilisé par la purge **volontaire** d'un collaborateur, qui ne doit
    pas toucher aux données des autres.

    Le journal d'audit reçoit **une entrée par entreprise concernée**,
    avec le détail de ce qui a été retiré. Une entreprise dont rien n'a
    été retiré n'est pas journalisée : une purge sans effet ne laisse
    pas de trace inutile.
    """
    instant = maintenant or datetime.now(UTC)
    seuil_collecte = _seuil(settings.retention_collecte_jours, instant)
    seuil_agents = _seuil(settings.retention_agents_jours, instant)
    seuil_jetons = _seuil(settings.retention_jetons_jours, instant)

    rapport_globaux = RapportParEntreprise()

    with portee_plateforme():
        if organisation is not None:
            entreprises = [organisation]
        else:
            entreprises = list(session.scalars(select(Organization.id)).all())

    for identifiant in entreprises:
        with contexte_organization(identifiant):
            rapport = _purger_entreprise(
                session,
                identifiant,
                maintenant=instant,
                seuil_collecte=seuil_collecte,
                seuil_agents=seuil_agents,
                seuil_jetons=seuil_jetons,
            )
            rapport_globaux.rapports[str(identifiant)] = rapport

            if not rapport.vide():
                journaliser(
                    session,
                    actor=ACTEUR,
                    action=ACTION,
                    target="donnees de l'entreprise",
                    detail=rapport.resume(),
                )
            # La validation (flush) est faite **dans** le contexte de
            # l'entreprise : le journal d'audit porte son organisation, et
            # une purge lancee par le worker hors de tout contexte ne leve
            # pas `TenantNonDefini`.
            session.flush()

    return rapport_globaux


def etat(session: Session) -> dict[str, Any]:
    """Volume des catégories purgeables, pour la supervision.

    Le service **ne purge rien** : il donne l'état des lieux, et c'est la
    purge quotidienne qui fait le travail.
    """
    with portee_plateforme():
        return {
            "evenements": int(
                session.scalar(select(func.count()).select_from(CollectionEvent)) or 0
            ),
            "executions": int(session.scalar(select(func.count()).select_from(CollectionRun)) or 0),
            "preuves": int(session.scalar(select(func.count()).select_from(Evidence)) or 0),
            "jetons": int(session.scalar(select(func.count()).select_from(RefreshToken)) or 0),
            "productions": int(
                session.scalar(select(func.count()).select_from(AgentArtifact)) or 0
            ),
            "organisations": int(
                session.scalar(select(func.count()).select_from(Organization)) or 0
            ),
        }
