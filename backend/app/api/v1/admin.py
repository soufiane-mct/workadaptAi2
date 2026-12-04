"""Espace administrateur : annuaire des comptes et validation des rôles.

Toutes les routes exigent le rôle `ADMIN` validé : la garde est appliquée côté
serveur, indépendamment de ce qu'affiche le frontend.
"""

import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import require_role
from app.core.db import get_db
from app.models import DataSource, User
from app.models.enums import DataSourceStatus, Role
from app.schemas.auth import ManagerAssignmentIn, PendingAccountsOut, RefuseRoleIn, UserOut
from app.schemas.collection import PlatformDataSourceOut
from app.services import equipe as equipe_service
from app.services.accounts import (
    AccountAlreadyDecided,
    ApprovalNotAllowed,
    UnknownAccount,
    pending_accounts,
    refuse_role,
    user_payload,
    validate_role,
)

router = APIRouter(prefix="/admin", tags=["administration"])

_admin_only = require_role(Role.ADMIN)


@router.get("/comptes", response_model=list[UserOut])
def comptes(
    session: Session = Depends(get_db),
    current_user: User = Depends(_admin_only),
) -> list[UserOut]:
    """Annuaire des comptes : réservé à l'administrateur."""
    utilisateurs = session.scalars(select(User).order_by(User.created_at)).all()
    del current_user
    return [user_payload(utilisateur) for utilisateur in utilisateurs]


@router.get("/comptes/en-attente", response_model=PendingAccountsOut)
def comptes_en_attente(
    session: Session = Depends(get_db),
    current_user: User = Depends(_admin_only),
) -> PendingAccountsOut:
    """Comptes dont le rôle demande encore une décision.

    La file et son effectif sont établis par le serveur : le frontend ne
    recalcule rien.
    """
    del current_user
    en_attente = pending_accounts(session)
    return PendingAccountsOut(
        total=len(en_attente),
        accounts=[user_payload(utilisateur) for utilisateur in en_attente],
    )


@router.get("/sources", response_model=list[PlatformDataSourceOut])
def sources_de_collecte(
    session: Session = Depends(get_db),
    current_user: User = Depends(_admin_only),
) -> list[PlatformDataSourceOut]:
    """Sources de collecte de la plateforme : état agrégé, sans activité nominative.

    L'administrateur surveille l'infrastructure de collecte, pas la vie
    professionnelle des collaborateurs : la réponse agrège les sources par
    code, sans nom ni trace d'évènement.
    """
    del current_user
    lignes = session.execute(
        select(
            DataSource.code,
            DataSource.label,
            DataSource.description,
            DataSource.status,
            DataSource.last_sync,
            DataSource.records,
            DataSource.employee_id,
        )
    ).all()

    agrege: dict[str, PlatformDataSourceOut] = {}
    for code, label, description, etat, last_sync, records, _ in lignes:
        source = agrege.get(code.value)
        if source is None:
            agrege[code.value] = PlatformDataSourceOut(
                code=code,
                label=label,
                description=description,
                status=etat.value,
                last_sync=last_sync,
                records=records,
                owners=1,
            )
            continue
        source.owners += 1
        source.records += records
        if last_sync is not None and (source.last_sync is None or last_sync > source.last_sync):
            source.last_sync = last_sync
        # Une source est connectée quand tous les équipements le sont ;
        # elle est partielle dès qu'un seul l'est.
        if etat == DataSourceStatus.CONNECTED:
            if source.status == DataSourceStatus.NOT_CONNECTED.value:
                source.status = DataSourceStatus.PARTIAL.value
        elif source.status == DataSourceStatus.CONNECTED.value:
            source.status = DataSourceStatus.PARTIAL.value

    return sorted(agrege.values(), key=lambda source: source.label)


@router.post("/comptes/{user_id}/valider-role", response_model=UserOut)
def valider_role(
    user_id: uuid.UUID,
    session: Session = Depends(get_db),
    current_user: User = Depends(_admin_only),
) -> UserOut:
    """Valide le rôle d'un compte : le serveur devient la référence."""
    try:
        utilisateur = validate_role(session, user_id, current_user)
    except UnknownAccount as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Compte introuvable.",
        ) from error
    except AccountAlreadyDecided as error:
        # Le compte existe et la demande a déjà été tranchée : le dire
        # clairement évite de faire croire à un compte disparu.
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(error),
        ) from error
    except ApprovalNotAllowed as error:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(error),
        ) from error
    return user_payload(utilisateur)


@router.post("/comptes/{user_id}/refuser-role", response_model=UserOut)
def refuser_role(
    user_id: uuid.UUID,
    donnees: RefuseRoleIn,
    session: Session = Depends(get_db),
    current_user: User = Depends(_admin_only),
) -> UserOut:
    """Refuse le rôle demandé : le motif est conservé et sera présenté."""
    try:
        utilisateur = refuse_role(session, user_id, donnees.reason, current_user)
    except UnknownAccount as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Compte introuvable.",
        ) from error
    except AccountAlreadyDecided as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(error),
        ) from error
    except ApprovalNotAllowed as error:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(error),
        ) from error
    return user_payload(utilisateur)


@router.put("/comptes/{user_id}/encadrant", response_model=UserOut)
def affecter_l_encadrant(
    user_id: uuid.UUID,
    donnees: ManagerAssignmentIn,
    session: Session = Depends(get_db),
    current_user: User = Depends(_admin_only),
) -> UserOut:
    """Affecte (ou retire) l'encadrant direct d'un collaborateur.

    Un collaborateur a **au plus un** encadrant direct. L'encadrant doit
    porter le rôle `MANAGER` validé : c'est une règle du serveur, appliquée
    ici et non dans le navigateur. L'affectation est journalisée.
    """
    collaborateur = session.get(User, user_id)
    if collaborateur is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Compte introuvable.",
        )
    encadrant = None
    if donnees.manager_id is not None:
        encadrant = session.get(User, donnees.manager_id)
        if encadrant is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Compte encadrant introuvable.",
            )
    try:
        equipe_service.affecter_encadrant(
            session,
            collaborateur=collaborateur,
            encadrant=encadrant,
            auteur=current_user,
        )
    except equipe_service.InvalidAssignment as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(error),
        ) from error
    session.commit()
    session.refresh(collaborateur)
    return user_payload(collaborateur)
