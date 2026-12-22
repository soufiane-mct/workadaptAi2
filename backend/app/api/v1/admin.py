"""Espace administrateur : annuaire des comptes et validation des rôles.

Toutes les routes exigent le rôle `ADMIN` validé : la garde est appliquée côté
serveur, indépendamment de ce qu'affiche le frontend.
"""

import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import require_role
from app.core.db import get_db
from app.models import DataSource, User
from app.models.enums import DataSourceStatus, ProposalStatus, Role
from app.schemas.auth import ManagerAssignmentIn, PendingAccountsOut, RefuseRoleIn, UserOut
from app.schemas.agents_status import AgentsOverviewOut
from app.schemas.collection import PlatformDataSourceOut
from app.schemas.veille import (
    CompetenceSuivieOut,
    PropositionCatalogueOut,
    PropositionDecisionIn,
    RechercheWebEtatOut,
    SourcePropositionOut,
    VeilleDepotOut,
    VeilleEtatOut,
    VeilleLancementIn,
    VeilleMetierEtatOut,
)
from app.services import catalogue_proposals, market, websearch
from app.services import agent_status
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


# --------------------------------------------------------------------------
# Veille technologique : propositions, revue humaine, catalogue versionné
# --------------------------------------------------------------------------


def _proposition_out(proposition: Any) -> PropositionCatalogueOut:
    """Convertit une proposition en contrat d'interface."""
    sources: list[SourcePropositionOut] = []
    for source in proposition.sources or []:
        if not isinstance(source, dict):
            continue
        url = source.get("url")
        sources.append(
            SourcePropositionOut(
                url=url if isinstance(url, str) and url.startswith("http") else None,
                reference=url if isinstance(url, str) and not url.startswith("http") else None,
                date=str(source.get("date") or ""),
                date_publication=source.get("date_publication"),
                titre=str(source.get("titre") or ""),
                type=str(source.get("type") or "OBSERVATION"),
            )
        )
    return PropositionCatalogueOut(
        id=proposition.id,
        outil=proposition.outil,
        libelle=proposition.libelle,
        famille=proposition.famille,
        justification=proposition.justification,
        sources=sources,
        competence_code=proposition.competence_code,
        statut=proposition.statut,
        origine=proposition.origine,
        catalogue_version=proposition.catalogue_version,
        version_appliquee=proposition.version_appliquee,
        motif=proposition.motif,
        created_at=proposition.created_at,
        decide_le=proposition.decide_le,
    )


def _proposition_ou_404(session: Session, identifiant: str) -> Any:
    """Proposition par identifiant, ou erreur 404."""
    proposition = catalogue_proposals.obtenir(session, identifiant)
    if proposition is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Proposition introuvable.",
        )
    return proposition


@router.get("/agents/etat", response_model=AgentsOverviewOut)
def etat_des_agents(
    session: Session = Depends(get_db),
    current_user: User = Depends(require_role(Role.ADMIN, Role.RH)),
) -> AgentsOverviewOut:
    """État **réel** des agents, lu dans la file de travaux.

    La réponse ne contient aucune charge utile, aucun nom de collaborateur
    et aucun message de fournisseur : seulement des compteurs, des
    horodatages, des latences et des codes d'erreur.

    Une page qui afficherait des agents sans travail est donc impossible :
    un agent sans exécution sort `IDLE` avec des compteurs à zéro.
    """
    del current_user
    return agent_status.apercu(session)


@router.get("/veille", response_model=VeilleEtatOut)
def etat_de_la_veille(
    session: Session = Depends(get_db),
    current_user: User = Depends(_admin_only),
) -> VeilleEtatOut:
    """État de la veille : catalogue, propositions et budget de recherche.

    L'agent de veille ne publie rien : son état est montré pour que
    l'administrateur sache ce qui a été produit, et rien de plus.
    """
    del current_user
    from app.agents import watch

    etat = catalogue_proposals.etat(session)
    recherche = websearch.etat(session)
    propositions = catalogue_proposals.lister(session, maximum=100)
    return VeilleEtatOut(
        catalogue=etat["catalogue"],
        propositions=etat["propositions"],
        recherche_web=RechercheWebEtatOut(**recherche),
        agent=watch.etat(session),
        propositions_liste=[_proposition_out(p) for p in propositions],
        competences=[CompetenceSuivieOut(**competence) for competence in etat["competences"]],
    )


@router.get("/veille-metier", response_model=VeilleMetierEtatOut)
def etat_de_la_veille_metier(
    session: Session = Depends(get_db),
    current_user: User = Depends(_admin_only),
) -> VeilleMetierEtatOut:
    """État de la veille métier : exigences établies, sources et agent.

    La veille métier porte sur le **marché**, pas sur les personnes : elle
    n'énonce que ce que les sources établissent, et elle ne modifie ni
    niveau, ni cible, ni parcours.

    Chaque exigence affichée porte sa **source** : l'adresse, la date de
    publication, la date de consultation, et le modèle qui l'a formulée.
    """
    del current_user
    from app.agents import veille_metier

    etat = veille_metier.etat(session)
    exigences: list[Any] = []
    for competence in etat.get("competences") or []:
        code = str(competence.get("code") or "")
        exigences.extend(market.exigences_pour_competence(session, code))
    return VeilleMetierEtatOut(
        agent=etat,
        marche=etat.get("marche") or {},
        exigences=[
            {
                "id": ligne.exigence_hash,
                "skill_code": ligne.skill_code,
                "competence_label": ligne.competence_label,
                "exigence": ligne.exigence,
                "nature": ligne.nature,
                "importance": ligne.importance,
                "explicite": ligne.explicite,
                "source_url": ligne.source_url,
                "source_title": ligne.source_title,
                "source_date": ligne.source_date.isoformat() if ligne.source_date else None,
                "retrieved_at": ligne.retrieved_at.isoformat() if ligne.retrieved_at else None,
                "provider": ligne.provider,
                "model": ligne.model,
            }
            for ligne in exigences
        ],
        recherche_web=RechercheWebEtatOut(**websearch.etat(session)),
    )


@router.get("/veille/propositions", response_model=list[PropositionCatalogueOut])
def lister_les_propositions(
    statut: ProposalStatus | None = None,
    session: Session = Depends(get_db),
    current_user: User = Depends(_admin_only),
) -> list[PropositionCatalogueOut]:
    """Liste des propositions de catalogue, filtrables par état."""
    del current_user
    propositions = catalogue_proposals.lister(session, statut=statut, maximum=200)
    return [_proposition_out(proposition) for proposition in propositions]


@router.post(
    "/veille/propositions/{proposition_id}/approuver",
    response_model=PropositionCatalogueOut,
)
def approuver_une_proposition(
    proposition_id: str,
    donnees: PropositionDecisionIn,
    session: Session = Depends(get_db),
    current_user: User = Depends(_admin_only),
) -> PropositionCatalogueOut:
    """Approuve une proposition : le catalogue gagne une **version**.

    C'est le **seul** chemin de publication. Le serveur refuse une
    compétence visée qui n'existe pas, et il refuse d'approuver un outil
    déjà connu. La décision est journalisée.
    """
    proposition = _proposition_ou_404(session, proposition_id)
    try:
        catalogue_proposals.approuver(
            session,
            proposition,
            decide_par=current_user,
            code_competence=donnees.competence_code,
            motif=donnees.motif,
        )
    except catalogue_proposals.PropositionRefusee as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(error),
        ) from error
    session.commit()
    session.refresh(proposition)
    return _proposition_out(proposition)


@router.post(
    "/veille/propositions/{proposition_id}/refuser",
    response_model=PropositionCatalogueOut,
)
def refuser_une_proposition(
    proposition_id: str,
    donnees: PropositionDecisionIn,
    session: Session = Depends(get_db),
    current_user: User = Depends(_admin_only),
) -> PropositionCatalogueOut:
    """Refuse une proposition : le motif est conservé et sera présenté."""
    proposition = _proposition_ou_404(session, proposition_id)
    try:
        catalogue_proposals.refuser(
            session,
            proposition,
            decide_par=current_user,
            motif=donnees.motif,
        )
    except catalogue_proposals.PropositionRefusee as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(error),
        ) from error
    session.commit()
    session.refresh(proposition)
    return _proposition_out(proposition)


@router.post(
    "/veille/propositions/{proposition_id}/demander-modification",
    response_model=PropositionCatalogueOut,
)
def demander_modification_une_proposition(
    proposition_id: str,
    donnees: PropositionDecisionIn,
    session: Session = Depends(get_db),
    current_user: User = Depends(_admin_only),
) -> PropositionCatalogueOut:
    """Demande une modification : la proposition revient au producteur."""
    proposition = _proposition_ou_404(session, proposition_id)
    try:
        catalogue_proposals.demander_modification(
            session,
            proposition,
            decide_par=current_user,
            motif=donnees.motif,
        )
    except catalogue_proposals.PropositionRefusee as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(error),
        ) from error
    session.commit()
    session.refresh(proposition)
    return _proposition_out(proposition)


@router.post("/veille/lancer", response_model=VeilleDepotOut)
def lancer_une_veille(
    donnees: VeilleLancementIn,
    session: Session = Depends(get_db),
    current_user: User = Depends(_admin_only),
) -> VeilleDepotOut:
    """Dépose une veille : le service HTTP n'appelle **aucun** fournisseur.

    Le service dépose un travail ; c'est le worker qui fait la recherche
    web, puis l'appel au modèle. Le compte rendu dit ce qui a été déposé,
    et ce qui a été bloqué.
    """
    del current_user
    from app.agents import watch
    from app.core.tenant import organisation_synthetique

    resultat = watch.deposer_veille(
        session,
        requetes_web=donnees.requetes_web,
        donnees_reelles=not organisation_synthetique(session),
    )
    session.commit()
    return VeilleDepotOut(
        candidats=resultat.candidats,
        sources=resultat.sources,
        requetes_web=resultat.requetes_web,
        lots=resultat.lots,
        jobs=resultat.jobs,
        bloque=resultat.bloque,
        message=resultat.message,
    )
