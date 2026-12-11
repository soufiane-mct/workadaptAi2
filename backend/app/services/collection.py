"""Collecte permanente : appareils, ingestion et agrégation des observations.

Le collecteur local n'est jamais modifié : le serveur accepte le format
qu'il produit déjà (`{"schema_version": 3, "events": [...]}`) et se contente de
le dédupliquer, de l'attribuer au bon collaborateur et de le restituer en
français.
"""

import secrets
import uuid
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.core.security import hash_token
from app.core.tenant import exiger_organization
from app.models import (
    CollectionEvent,
    CollectionRun,
    Consent,
    DataSource,
    Device,
)
from app.models.enums import (
    CollectionEventType,
    CollectionRunKind,
    CollectionRunStatus,
    CollectionSource,
    DataSourceStatus,
)
from app.schemas.collection import CollectorEvent, IngestionBatch
from app.services import analysis

# La correspondance entre un outil observé et une compétence suivie est
# décidée dans le module d'analyse : c'est le seul endroit où elle vit, pour
# que l'exposition et la déclaration soient interprétées de la même façon.
OUTILS_VERSES = analysis.OUTILS_VERSES


class DeviceAlreadyRegistered(Exception):
    """Cet appareil est déjà rattaché à un autre compte."""


class CollectionNotAllowed(Exception):
    """Le collaborateur a retiré son consentement de collecte."""


class UnknownDevice(Exception):
    """Le jeton de synchronisation ne correspond à aucun appareil."""


@dataclass
class IngestionReport:
    """Compte rendu d'une ingestion."""

    run_id: uuid.UUID
    received: int = 0
    accepted: int = 0
    duplicates: int = 0
    rejected: int = 0
    reasons: list[str] = field(default_factory=list)


@dataclass
class Observation:
    """Observation agrégée, prête à être affichée au collaborateur."""

    id: str
    at: datetime
    label: str
    detail: str
    skill_codes: list[str]
    observed: bool
    confidence: float
    proof: str
    source: CollectionSource = CollectionSource.COLLECTOR
    type: CollectionEventType = CollectionEventType.APP_USAGE


@dataclass
class _Groupe:
    """Agrégat interne : un outil sur une journée."""

    outil: str
    jour: date
    duree: float = 0.0
    sessions: int = 0
    confiance: list[float] = field(default_factory=list)
    codes: set[str] = field(default_factory=set)
    premier: datetime | None = None
    dernier: datetime | None = None


def issue_sync_token() -> str:
    """Jeton opaque du poste émetteur : seul son empreinte est conservée."""
    return secrets.token_urlsafe(48)


def resolve_device(session: Session, token: str) -> Device:
    """Retrouve l'appareil associé à un jeton de synchronisation."""
    device = session.scalar(select(Device).where(Device.sync_token_hash == hash_token(token)))
    if device is None:
        raise UnknownDevice()
    return device


def register_device(
    session: Session,
    employee_id: str,
    device_id: str,
    label: str | None,
    platform: str | None,
) -> tuple[Device, str]:
    """Rattache un poste au collaborateur et lui délivre un jeton de synchronisation."""
    now = datetime.now(UTC)
    token = issue_sync_token()
    existing = session.scalar(select(Device).where(Device.device_id == device_id))

    if existing is not None:
        if existing.employee_id != employee_id:
            raise DeviceAlreadyRegistered()
        existing.sync_token_hash = hash_token(token)
        existing.label = label or existing.label
        existing.platform = platform or existing.platform
        existing.last_seen_at = now
        device = existing
    else:
        device = Device(
            employee_id=employee_id,
            device_id=device_id,
            label=label,
            platform=platform,
            last_seen_at=now,
            sync_token_hash=hash_token(token),
        )
        session.add(device)

    session.commit()
    session.refresh(device)
    return device, token


def outil_de(evenement: CollectorEvent) -> str:
    """Nom lisible de l'outil observé."""
    application = evenement.app or {}
    outil = application.get("tool") or application.get("name") or evenement.data or {}
    if isinstance(outil, dict):
        outil = outil.get("app") or outil.get("title") or ""
    return str(outil or "Poste de travail")


def competences_de(evenement: CollectorEvent) -> list[str]:
    """Compétences_followies déduites de l'outil observé."""
    application = evenement.app or {}
    outil = str(application.get("tool") or application.get("name") or "").strip().lower()
    if not outil:
        return []
    code = OUTILS_VERSES.get(outil)
    return [code] if code else []


def confiance_de(evenement: CollectorEvent) -> float:
    """Confiance associée à l'observation, bornée entre 0 et 1."""
    contexte = evenement.work_context or {}
    role = evenement.role or {}
    candidates = [
        contexte.get("confidence"),
        role.get("confidence"),
    ]
    for candidat in candidates:
        if isinstance(candidat, (int, float)):
            return max(0.0, min(1.0, float(candidat)))
    return 0.5


def libelle_evenement(evenement: CollectorEvent) -> tuple[str, str, str]:
    """Construit le libellé, le détail et la preuve d'une observation."""
    outil = outil_de(evenement)
    duree = evenement.duration_seconds or 0.0
    if evenement.event_type == "idle_status":
        libelle = "Inactivité observée sur le poste"
        detail = (
            "Le poste a été constaté inactif : cette durée ne compte pas "
            "comme du temps de travail effectif."
        )
    else:
        libelle = f"{outil} — {formater_duree(duree)} d'activité"
        detail = (
            "Activité de bureau relevée par le collecteur local. "
            "La maîtrise n'est pas déduite de la seule présence : "
            "une évaluation reste nécessaire."
        )
    preuve = f"Collecteur local · poste {evenement.device_id[:8]} · relevé du collecteur"
    return libelle, detail, preuve


def formater_duree(secondes: float) -> str:
    """Durée en français lisible : « 2 h 40 », « 45 min », « 30 s »."""
    total = int(round(secondes))
    if total < 60:
        return f"{total} s"
    minutes = total // 60
    if minutes < 60:
        return f"{minutes} min"
    heures, reste = divmod(minutes, 60)
    if reste == 0:
        return f"{heures} h"
    return f"{heures} h {reste:02d}"


def _periode_label(jour: date, aujourdhui: date) -> str:
    ecart = (aujourdhui - jour).days
    if ecart == 0:
        return "aujourd'hui"
    if ecart == 1:
        return "hier"
    return jour.strftime("le %d %m")


def consent_collecte(session: Session, employee_id: str) -> bool:
    """Vrai si le collaborateur a accepté la collecte."""
    consentement = session.scalar(select(Consent).where(Consent.employee_id == employee_id))
    return consentement is not None and consentement.collect


def ingest_batch(session: Session, device: Device, batch: IngestionBatch) -> IngestionReport:
    """Enregistre un lot d'événements et met à jour l'exécution et la source."""
    employee_id = device.employee_id
    if not consent_collecte(session, employee_id):
        raise CollectionNotAllowed()

    started = datetime.now(UTC)
    execution = CollectionRun(
        employee_id=employee_id,
        kind=CollectionRunKind.DAILY,
        status=CollectionRunStatus.SUCCESS,
        started_at=started,
        events_count=0,
        new_gaps=0,
        sources_used=[CollectionSource.COLLECTOR.value],
    )
    session.add(execution)
    session.flush()

    report = IngestionReport(run_id=execution.id, received=len(batch.events))
    # Compétence exposée → heure **réelle** du fait observé le plus récent.
    codes_exposes: dict[str, datetime] = {}

    for evenement in batch.events:
        if evenement.device_id != device.device_id:
            report.rejected += 1
            report.reasons.append("Appareil déclaré différent de l'appareil enregistré.")
            continue

        libelle, detail, preuve = libelle_evenement(evenement)
        statement = (
            pg_insert(CollectionEvent)
            .values(
                id=uuid.uuid4(),
                organization_id=exiger_organization(),
                employee_id=employee_id,
                event_id=evenement.event_id,
                run_id=execution.id,
                source=CollectionSource.COLLECTOR,
                event_type=CollectionEventType.APP_USAGE,
                occurred_at=evenement.event_start,
                label=libelle,
                detail=detail,
                skill_codes=competences_de(evenement),
                observed=True,
                confidence=confiance_de(evenement),
                proof=preuve,
                payload=evenement.model_dump(mode="json"),
            )
            # La déduplication porte sur le triplet (organisation,
            # collaborateur, fait) : l'identifiant du relevé ne contient ni
            # la personne ni le poste, et deux entreprises peuvent relever
            # le même fait sans se cannibaliser.
            .on_conflict_do_nothing(
                index_elements=[
                    CollectionEvent.organization_id,
                    CollectionEvent.employee_id,
                    CollectionEvent.event_id,
                ]
            )
            .returning(CollectionEvent.id)
        )
        # `RETURNING` ne rend rien si l'événement était déjà connu : c'est la
        # déduplication qui fait foi, pas le compteur du pilote.
        if session.execute(statement).first() is not None:
            report.accepted += 1
            for code in competences_de(evenement):
                moment_fait = evenement.event_start
                if moment_fait.tzinfo is None:
                    moment_fait = moment_fait.replace(tzinfo=UTC)
                connu = codes_exposes.get(code)
                if connu is None or moment_fait > connu:
                    codes_exposes[code] = moment_fait
        else:
            report.duplicates += 1

    finished = datetime.now(UTC)
    execution.events_count = report.accepted
    execution.finished_at = finished
    if report.rejected:
        execution.status = CollectionRunStatus.PARTIAL
        execution.error = " ; ".join(dict.fromkeys(report.reasons))[:500]
    device.last_seen_at = finished

    _mettre_a_jour_source(session, employee_id, finished, report.accepted)

    # Les relevés acceptés alimentent l'analyse des compétences. L'exposition
    # ne prouve aucune maîtrise : elle ne modifie jamais un niveau et ne crée
    # aucun déficit numérique.
    #
    # La fenêtre d'analyse est bornée : un fait plus ancien que la fenêtre
    # configurée reste conservé (le relevé brut demeure la trace) mais n'est
    # pas réinjecté dans l'analyse — il est périmé.
    if codes_exposes:
        limite = finished - timedelta(days=analysis.fenetre_analyse_jours())
        exposures = {
            code: moment_fait
            for code, moment_fait in codes_exposes.items()
            if moment_fait >= limite
        }
        if exposures:
            resultat = analysis.exposer(
                session,
                employee_id,
                list(exposures),
                moment=finished,
                moments=exposures,
            )
            execution.new_gaps = resultat.nouveaux_ecarts

    session.commit()
    return report


def _mettre_a_jour_source(
    session: Session, employee_id: str, moment: datetime, ajoutes: int
) -> None:
    """Met à jour la fiche de la source « Collecteur local »."""
    source = session.scalar(
        select(DataSource).where(
            DataSource.employee_id == employee_id,
            DataSource.code == CollectionSource.COLLECTOR,
        )
    )
    if source is None:
        source = DataSource(
            employee_id=employee_id,
            code=CollectionSource.COLLECTOR,
            label="Collecteur local",
            description="Activité de bureau observée",
            status=DataSourceStatus.CONNECTED,
        )
        session.add(source)
    source.last_sync = moment
    source.records = (source.records or 0) + ajoutes
    source.status = DataSourceStatus.CONNECTED


def enregistrer_source_documentaire(
    session: Session,
    employee_id: str,
    *,
    code: CollectionSource,
    label: str,
    description: str,
    event_type: CollectionEventType,
    titre: str,
    detail: str,
    preuve: str,
    skill_codes: list[str],
    confiance: float,
    payload: dict[str, Any],
) -> CollectionEvent:
    """Enregistre un document declaratif comme événement de collecte.

    Un CV, un entretien ou une formation antérieure sont des **sources
    déclaratives** : ils sont conservés dans le même fil que les faits
    observés, avec leur propre source, leur propre confiance et une preuve
    qui permet de les relire. Ils ne sont jamais présentés comme des
    observations.
    """
    moment = datetime.now(UTC)
    evenement = CollectionEvent(
        employee_id=employee_id,
        event_id=f"{code.value.lower()}-{uuid.uuid4().hex[:16]}",
        source=code,
        event_type=event_type,
        occurred_at=moment,
        label=titre,
        detail=detail,
        skill_codes=list(skill_codes),
        observed=False,
        confidence=confiance,
        proof=preuve,
        payload=payload,
    )
    session.add(evenement)
    session.flush()

    source = session.scalar(
        select(DataSource).where(
            DataSource.employee_id == employee_id,
            DataSource.code == code,
        )
    )
    if source is None:
        source = DataSource(
            employee_id=employee_id,
            code=code,
            label=label,
            description=description,
            status=DataSourceStatus.CONNECTED,
        )
        session.add(source)
    source.last_sync = moment
    source.records = (source.records or 0) + 1
    source.status = DataSourceStatus.CONNECTED
    return evenement


def agreger_observations(
    session: Session, employee_id: str, jours: int = 30, maximum: int = 50
) -> list[Observation]:
    """Regroupe les relevés bruts par outil et par jour.

    Le serveur conserve le relevé fin dans `collection_events` et restitue une
    lecture agrégée : c'est ce que le collaborateur lit dans son fil.

    Les faits de formation — preuves d'étape et fin de parcours — sont
    réinjectés dans la même collecte permanente : ils apparaissent donc dans le
    même fil, avec leur propre source et leur propre libellé.
    """
    debut = datetime.now(UTC) - timedelta(days=jours)
    evenements = session.scalars(
        select(CollectionEvent)
        .where(
            CollectionEvent.employee_id == employee_id,
            CollectionEvent.source == CollectionSource.COLLECTOR,
            CollectionEvent.occurred_at >= debut,
        )
        .order_by(CollectionEvent.occurred_at.desc())
    ).all()

    aujourdhui = datetime.now(UTC).date()
    groupes: dict[tuple[str, date], _Groupe] = {}

    for evenement in evenements:
        brut = evenement.payload or {}
        application = brut.get("app") or {}
        outil = str(application.get("tool") or application.get("name") or "Poste de travail")
        jour = evenement.occurred_at.date()
        groupe = groupes.setdefault((outil, jour), _Groupe(outil=outil, jour=jour))
        groupe.duree += float(brut.get("duration_seconds") or 0.0)
        groupe.sessions += 1
        groupe.confiance.append(evenement.confidence)
        groupe.codes.update(evenement.skill_codes)
        if groupe.premier is None or evenement.occurred_at < groupe.premier:
            groupe.premier = evenement.occurred_at
        if groupe.dernier is None or evenement.occurred_at > groupe.dernier:
            groupe.dernier = evenement.occurred_at

    observations: list[Observation] = []
    for groupe in groupes.values():
        if groupe.premier is None:
            continue
        observations.append(
            Observation(
                id=f"obs-{groupe.outil}-{groupe.jour.isoformat()}".lower().replace(" ", "-"),
                at=groupe.premier,
                label=(
                    f"{groupe.outil} — {formater_duree(groupe.duree)} "
                    f"{_periode_label(groupe.jour, aujourdhui)}"
                ),
                detail=(
                    f"{groupe.sessions} session(s) de travail observée(s) sur le poste. "
                    "La maîtrise n'est pas déduite de la seule présence : "
                    "une évaluation reste nécessaire."
                ),
                skill_codes=sorted(groupe.codes),
                observed=True,
                confidence=(
                    round(sum(groupe.confiance) / len(groupe.confiance), 2)
                    if groupe.confiance
                    else 0.5
                ),
                proof=f"Collecteur local · {groupe.sessions} session(s)",
            )
        )

    observations.sort(key=lambda observation: observation.at, reverse=True)
    return observations[:maximum]


def faits_declaratifs(
    session: Session, employee_id: str, jours: int = 30, maximum: int = 50
) -> list[Observation]:
    """Faits déclaratifs et de formation réinjectés dans la collecte permanente.

    Une preuve d'étape vérifiée et une fin de parcours sont des observations
    à part entière : le collaborateur les relit dans son fil, et le superviseur
    retrouve la trace de ce qui a été fait.

    Un document déclaratif — un CV transmis — relève de la même logique : il
    est daté, sourcé et **déclaratif**, jamais observé. S'il était absent du
    fil, le collaborateur ne verrait jamais la trace de ce qu'il a déposé.
    """
    debut = datetime.now(UTC) - timedelta(days=jours)
    evenements = session.scalars(
        select(CollectionEvent)
        .where(
            CollectionEvent.employee_id == employee_id,
            CollectionEvent.source.in_(
                (
                    CollectionSource.TRAINING_STEP,
                    CollectionSource.TRAINING_COMPLETION,
                    CollectionSource.EVALUATION_RESULT,
                    CollectionSource.CV,
                    CollectionSource.INTERVIEW,
                )
            ),
            CollectionEvent.occurred_at >= debut,
        )
        .order_by(CollectionEvent.occurred_at.desc())
        .limit(maximum)
    ).all()

    return [
        Observation(
            id=f"obs-{evenement.event_id}".lower(),
            at=evenement.occurred_at,
            label=evenement.label,
            detail=evenement.detail or "",
            skill_codes=list(evenement.skill_codes or []),
            observed=bool(evenement.observed),
            confidence=float(evenement.confidence),
            proof=evenement.proof or "",
            source=evenement.source,
            type=evenement.event_type,
        )
        for evenement in evenements
    ]
