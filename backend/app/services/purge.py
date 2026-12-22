"""Purge volontaire des données de collecte.

Le collaborateur peut demander, à tout moment, que les données brutes de
collecte soient effacées de la plateforme. Cette purge est **stricte** : elle
ne touche jamais ce qui porte une preuve de maîtrise ou une trace de
décision.

Ce qui est effacé :

- les relevés bruts issus du collecteur (`collection_events`) ;
- les exécutions de collecte (`collection_runs`) ;
- les preuves issues du collecteur (`evidence` de source `COLLECTOR`) ;
- les écarts d'exposition sans demande de formation ;
- les estimations d'exposition (niveau placeholder) ;
- l'historique de niveau qui n'est ni formation ni évaluation ;
- les notifications d'exposition.

Ce qui est conservé, sans exception :

- les consentements et leur historique ;
- le journal d'audit ;
- les estimations évaluées ou certifiées, et les écarts vérifiés ;
- l'historique de formation et d'évaluation ;
- les demandes de formation, programmes, progressions et preuves d'étape ;
- les évaluations, rapports d'évaluation, certificats et remédiations ;
- les lignes de poste : le poste reste listé, mais son jeton de
  synchronisation est révoqué (`sync_token_hash` remis à `NULL`), pour que
  l'émission cesse immédiatement.

La purge est **auditée** : elle écrit une entrée d'audit qui décrit ce qui a
été effacé et ce qui a été conservé.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.models import (
    AuditEntry,
    Certificate,
    CollectionEvent,
    CollectionRun,
    Consent,
    ConsentEvent,
    Device,
    Evaluation,
    EvaluationRecord,
    Evidence,
    Notification,
    Program,
    Remediation,
    SkillChangeCause,
    SkillEstimate,
    SkillEstimateHistory,
    SkillGap,
    StepEvidence,
    TrainingProgress,
    TrainingRequest,
)
from app.models.enums import (
    AppNotificationType,
    CollectionSource,
    GapBasis,
    SkillSource,
)

# Causes d'historique qui portent une vérification : elles sont conservées.
CAUSES_VERIFIEES = (SkillChangeCause.FORMATION, SkillChangeCause.EVALUATION)


@dataclass
class RapportPurge:
    """Compte rendu d'une purge : ce qui a disparu, ce qui reste."""

    employee_id: str
    evenements_supprimes: int = 0
    executions_supprimees: int = 0
    preuves_supprimees: int = 0
    ecarts_supprimes: int = 0
    estimations_supprimees: int = 0
    historique_supprime: int = 0
    notifications_supprimees: int = 0
    jetons_revoques: int = 0
    conservees: dict[str, int] = field(default_factory=dict)

    @property
    def total_supprime(self) -> int:
        """Nombre total d'éléments effacés."""
        return (
            self.evenements_supprimes
            + self.executions_supprimees
            + self.preuves_supprimees
            + self.ecarts_supprimes
            + self.estimations_supprimees
            + self.historique_supprime
            + self.notifications_supprimees
        )


def _compter(session: Session, requete) -> int:
    """Nombre de lignes correspondant à une requête de sélection."""
    return int(session.scalar(select(func.count()).select_from(requete.subquery())) or 0)


def _conserver(session: Session, employee_id: str) -> dict[str, int]:
    """Ce que la purge laisse en place, dénombré."""
    return {
        "consentements": _compter(
            session, select(Consent).where(Consent.employee_id == employee_id)
        ),
        "evenements_consentement": _compter(
            session, select(ConsentEvent).where(ConsentEvent.employee_id == employee_id)
        ),
        "entrees_audit": _compter(
            session, select(AuditEntry).where(AuditEntry.employee_id == employee_id)
        ),
        "estimations_verifiees": _compter(
            session,
            select(SkillEstimate).where(
                SkillEstimate.employee_id == employee_id,
                SkillEstimate.source.in_((SkillSource.ASSESSED, SkillSource.CERTIFIED)),
            ),
        ),
        "ecarts_verifies": _compter(
            session,
            select(SkillGap).where(
                SkillGap.employee_id == employee_id,
                SkillGap.basis == GapBasis.VERIFIED,
            ),
        ),
        "historique_verifie": _compter(
            session,
            select(SkillEstimateHistory).where(
                SkillEstimateHistory.employee_id == employee_id,
                SkillEstimateHistory.cause.in_(CAUSES_VERIFIEES),
            ),
        ),
        "demandes_formation": _compter(
            session, select(TrainingRequest).where(TrainingRequest.employee_id == employee_id)
        ),
        "programmes": _compter(
            session,
            select(Program)
            .join(TrainingRequest, TrainingRequest.id == Program.request_id)
            .where(TrainingRequest.employee_id == employee_id),
        ),
        "progressions": _compter(
            session,
            select(TrainingProgress).where(TrainingProgress.employee_id == employee_id),
        ),
        "preuves_etape": _compter(
            session, select(StepEvidence).where(StepEvidence.employee_id == employee_id)
        ),
        "evaluations": _compter(
            session, select(Evaluation).where(Evaluation.employee_id == employee_id)
        ),
        "rapports_evaluation": _compter(
            session, select(EvaluationRecord).where(EvaluationRecord.employee_id == employee_id)
        ),
        "certificats": _compter(
            session, select(Certificate).where(Certificate.employee_id == employee_id)
        ),
        "remediations": _compter(
            session, select(Remediation).where(Remediation.employee_id == employee_id)
        ),
    }


def purger_collecte(session: Session, employee_id: str) -> RapportPurge:
    """Efface les données de collecte d'un collaborateur, et les audite.

    La purge est irréversible pour les données de collecte : elle est
    donc **volontaire**, **explicitement demandée** par le collaborateur
    connecté, et **journalisée**.
    """
    rapport = RapportPurge(employee_id=employee_id)
    rapport.conservees = _conserver(session, employee_id)

    evenements = select(CollectionEvent).where(
        CollectionEvent.employee_id == employee_id,
        CollectionEvent.source == CollectionSource.COLLECTOR,
    )
    rapport.evenements_supprimes = _compter(session, evenements)
    session.execute(
        delete(CollectionEvent).where(
            CollectionEvent.employee_id == employee_id,
            CollectionEvent.source == CollectionSource.COLLECTOR,
        )
    )

    executions = select(CollectionRun).where(CollectionRun.employee_id == employee_id)
    rapport.executions_supprimees = _compter(session, executions)
    session.execute(delete(CollectionRun).where(CollectionRun.employee_id == employee_id))

    preuves = select(Evidence).where(
        Evidence.employee_id == employee_id,
        Evidence.source == CollectionSource.COLLECTOR,
    )
    rapport.preuves_supprimees = _compter(session, preuves)
    session.execute(
        delete(Evidence).where(
            Evidence.employee_id == employee_id,
            Evidence.source == CollectionSource.COLLECTOR,
        )
    )

    # Les écarts d'exposition sont ceux qui ne portent aucune demande de
    # formation : un écart repris par un parcours reste attaché à ce parcours.
    ecarts = select(SkillGap).where(
        SkillGap.employee_id == employee_id,
        SkillGap.basis == GapBasis.EXPOSITION,
        SkillGap.request_id.is_(None),
    )
    rapport.ecarts_supprimes = _compter(session, ecarts)
    session.execute(
        delete(SkillGap).where(
            SkillGap.employee_id == employee_id,
            SkillGap.basis == GapBasis.EXPOSITION,
            SkillGap.request_id.is_(None),
        )
    )

    estimations = select(SkillEstimate).where(
        SkillEstimate.employee_id == employee_id,
        SkillEstimate.source == SkillSource.EXPOSITION,
    )
    rapport.estimations_supprimees = _compter(session, estimations)
    session.execute(
        delete(SkillEstimate).where(
            SkillEstimate.employee_id == employee_id,
            SkillEstimate.source == SkillSource.EXPOSITION,
        )
    )

    historique = select(SkillEstimateHistory).where(
        SkillEstimateHistory.employee_id == employee_id,
        SkillEstimateHistory.cause.not_in(CAUSES_VERIFIEES),
    )
    rapport.historique_supprime = _compter(session, historique)
    session.execute(
        delete(SkillEstimateHistory).where(
            SkillEstimateHistory.employee_id == employee_id,
            SkillEstimateHistory.cause.not_in(CAUSES_VERIFIEES),
        )
    )

    notifications = select(Notification).where(
        Notification.employee_id == employee_id,
        Notification.type == AppNotificationType.SKILL_EXPOSED,
    )
    rapport.notifications_supprimees = _compter(session, notifications)
    session.execute(
        delete(Notification).where(
            Notification.employee_id == employee_id,
            Notification.type == AppNotificationType.SKILL_EXPOSED,
        )
    )

    # Le poste reste listé, mais il n'émet plus rien : son jeton est révoqué.
    postes = session.scalars(select(Device).where(Device.employee_id == employee_id)).all()
    for poste in postes:
        if poste.sync_token_hash is not None:
            poste.sync_token_hash = None
            rapport.jetons_revoques += 1

    # Le collecteur ActivityWatch est arrêté : aucune synchronisation ne
    # doit réintroduire de données après la purge.
    from app.services.activitywatch import desactiver_collecteur

    desactiver_collecteur(session, employee_id, "Données de collecte purgées.")

    session.add(
        AuditEntry(
            actor=employee_id,
            action="Purge des données de collecte",
            target=employee_id,
            detail=(
                f"{rapport.total_supprime} élément(s) effacé(s) : "
                f"{rapport.evenements_supprimes} relevé(s), "
                f"{rapport.executions_supprimees} exécution(s), "
                f"{rapport.preuves_supprimees} preuve(s) du collecteur, "
                f"{rapport.ecarts_supprimes} écart(s) d'exposition, "
                f"{rapport.estimations_supprimees} estimation(s) d'exposition, "
                f"{rapport.historique_supprime} ligne(s) d'historique, "
                f"{rapport.notifications_supprimees} notification(s) — "
                f"{rapport.jetons_revoques} jeton(s) révoqué(s). "
                "Consentements, audit, niveaux vérifiés, historique de formation "
                "et certificats conservés."
            ),
            employee_id=employee_id,
        )
    )
    session.commit()
    return rapport
