"""Collecte : enregistrement des appareils, ingestion et fil des observations."""

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import employee_id_de, get_sync_device
from app.core.db import get_db
from app.core.tenant import contexte_organization
from app.models import (
    CollectionRun,
    DataSource,
    Device,
)
from app.schemas.collection import (
    CollectionEventOut,
    CollectionRunOut,
    DataSourceOut,
    DeviceOut,
    DeviceRegistration,
    DeviceWithToken,
    IngestionBatch,
    IngestionReportOut,
)
from app.services.collection import (
    CollectionNotAllowed,
    DeviceAlreadyRegistered,
    agreger_observations,
    faits_declaratifs,
    ingest_batch,
    register_device,
)

router = APIRouter(prefix="/collecte", tags=["collecte"])


@router.post("/appareils", response_model=DeviceWithToken, status_code=status.HTTP_201_CREATED)
def enregistrer_appareil(
    donnees: DeviceRegistration,
    employee_id: str = Depends(employee_id_de),
    session: Session = Depends(get_db),
) -> DeviceWithToken:
    """Rattache un poste au collaborateur et délivre son jeton de synchronisation.

    Le jeton n'est renvoyé qu'une seule fois : le serveur n'en conserve que
    l'empreinte.
    """
    try:
        appareil, jeton = register_device(
            session,
            employee_id,
            donnees.device_id,
            donnees.label,
            donnees.platform,
        )
    except DeviceAlreadyRegistered as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cet appareil est déjà rattaché à un autre compte.",
        ) from error
    return DeviceWithToken(
        id=appareil.id,
        device_id=appareil.device_id,
        label=appareil.label,
        platform=appareil.platform,
        last_seen_at=appareil.last_seen_at,
        sync_token=jeton,
    )


@router.get("/appareils", response_model=list[DeviceOut])
def lister_appareils(
    employee_id: str = Depends(employee_id_de),
    session: Session = Depends(get_db),
) -> list[DeviceOut]:
    """Postes autorisés du collaborateur connecté."""
    appareils = session.scalars(
        select(Device).where(Device.employee_id == employee_id).order_by(Device.created_at)
    ).all()
    return [
        DeviceOut(
            id=appareil.id,
            device_id=appareil.device_id,
            label=appareil.label,
            platform=appareil.platform,
            last_seen_at=appareil.last_seen_at,
        )
        for appareil in appareils
    ]


@router.post("/evenements", response_model=IngestionReportOut)
def ingerer(
    lot: IngestionBatch,
    appareil: Device = Depends(get_sync_device),
    session: Session = Depends(get_db),
) -> IngestionReportOut:
    """Reçoit un lot d'événements envoyé par le collecteur local.

    Le format est celui que le collecteur produit déjà : le collecteur n'a
    besoin d'aucune modification.

    Le jeton de synchronisation ne porte pas l'organisation : c'est
    l'**appareil** qui la porte. Le traitement se fait donc dans le
    périmètre de l'appareil, et jamais dans celui d'une autre
    entreprise.
    """
    try:
        with contexte_organization(appareil.organization_id):
            rapport = ingest_batch(session, appareil, lot)
    except CollectionNotAllowed as error:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                "La collecte est désactivée pour ce compte : "
                "aucun nouvel événement n'est enregistré."
            ),
        ) from error
    return IngestionReportOut(
        run_id=rapport.run_id,
        received=rapport.received,
        accepted=rapport.accepted,
        duplicates=rapport.duplicates,
        rejected=rapport.rejected,
        reasons=rapport.reasons,
    )


@router.get("/evenements", response_model=list[CollectionEventOut])
def lister_observations(
    jours: int = Query(default=30, ge=1, le=365),
    employee_id: str = Depends(employee_id_de),
    session: Session = Depends(get_db),
) -> list[CollectionEventOut]:
    """Fil des observations du collaborateur, regroupées par outil et par jour.

    Les faits de formation — preuves d'étape, fin de parcours, résultat
    d'évaluation — et les documents déclaratifs — un CV transmis — sont
    réinjectés dans la même collecte et apparaissent donc dans ce fil, avec
    leur propre source.
    """
    observations = agreger_observations(session, employee_id, jours=jours)
    observations.extend(faits_declaratifs(session, employee_id, jours=jours))
    observations.sort(key=lambda observation: observation.at, reverse=True)
    return [
        CollectionEventOut(
            id=observation.id,
            at=observation.at,
            source=observation.source,
            type=observation.type,
            label=observation.label,
            detail=observation.detail,
            skill_codes=observation.skill_codes,
            observed=observation.observed,
            confidence=observation.confidence,
            proof=observation.proof,
        )
        for observation in observations
    ]


@router.get("/sources", response_model=list[DataSourceOut])
def lister_sources(
    employee_id: str = Depends(employee_id_de),
    session: Session = Depends(get_db),
) -> list[DataSourceOut]:
    """Sources de collecte du collaborateur et leur dernier état."""
    sources = session.scalars(
        select(DataSource).where(DataSource.employee_id == employee_id).order_by(DataSource.label)
    ).all()
    return [
        DataSourceOut(
            code=source.code,
            label=source.label,
            description=source.description,
            status=source.status.value,
            last_sync=source.last_sync,
            records=source.records,
        )
        for source in sources
    ]


@router.get("/executions", response_model=list[CollectionRunOut])
def lister_executions(
    employee_id: str = Depends(employee_id_de),
    session: Session = Depends(get_db),
) -> list[CollectionRunOut]:
    """Exécutions de collecte récentes, les échecs compris."""
    executions = session.scalars(
        select(CollectionRun)
        .where(CollectionRun.employee_id == employee_id)
        .order_by(CollectionRun.started_at.desc())
        .limit(20)
    ).all()
    return [
        CollectionRunOut(
            id=execution.id,
            kind=execution.kind.value,
            status=execution.status,
            started_at=execution.started_at,
            finished_at=execution.finished_at,
            events_count=execution.events_count,
            new_gaps=execution.new_gaps,
            sources_used=list(execution.sources_used or []),
            error=execution.error,
        )
        for execution in executions
    ]
