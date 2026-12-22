"""Pilotage : journal d'audit, KPI du CDC, agrégats RH et exports.

Deux surfaces, deux périmètres :

- le **journal d'audit** est nominatif (acteurs, cibles) : il est réservé à
  l'administrateur ;
- les **vues RH** sont agrégées : aucun nom, aucun e-mail et aucun
  identifiant de collaborateur n'y figure. La garde est appliquée côté
  serveur, jamais dans le navigateur.
"""

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.agents import analyst
from app.api.deps import require_role
from app.core.db import get_db
from app.models import User
from app.models.enums import Role
from app.schemas.pilotage import (
    AnalyseQuotidienneOut,
    AuditEntryOut,
    BoucleOut,
    CertificationsAgregatOut,
    ExportContentOut,
    ExportOut,
    KpiCaptureOut,
    KpiOut,
    SkillTrendOut,
    TrainingNeedOut,
)
from app.services import audit, pilotage

router = APIRouter(tags=["pilotage"])

_admin_only = require_role(Role.ADMIN)
_rh_ou_admin = require_role(Role.RH, Role.ADMIN)


@router.get("/audit", response_model=list[AuditEntryOut])
def journal(
    maximum: int = Query(default=200, ge=1, le=1000),
    action: str | None = None,
    cible: str | None = None,
    current_user: User = Depends(_admin_only),
    session: Session = Depends(get_db),
) -> list[AuditEntryOut]:
    """Journal d'audit : réservé à l'administrateur.

    Le journal est nominatif par nature : c'est la seule surface où les
    identités apparaissent en dehors de l'espace collaborateur.
    """
    del current_user
    entrees = audit.journal(
        session,
        maximum=maximum,
        action=action,
        cible=cible,
    )
    return [AuditEntryOut(**audit.detail_de(entree)) for entree in entrees]


@router.get("/rh/kpi", response_model=list[KpiOut])
def kpi(
    current_user: User = Depends(_rh_ou_admin),
    session: Session = Depends(get_db),
) -> list[KpiOut]:
    """Les 13 KPI du CDC, calculés sur les données enregistrées."""
    del current_user
    return [KpiOut(**kpi) for kpi in pilotage.kpis(session)]


@router.get("/rh/boucle", response_model=BoucleOut)
def boucle(
    current_user: User = Depends(_rh_ou_admin),
    session: Session = Depends(get_db),
) -> BoucleOut:
    """Compteurs agrégés de la boucle de développement."""
    del current_user
    return BoucleOut(**pilotage.boucle_de_developpement(session))


@router.get("/rh/certifications", response_model=CertificationsAgregatOut)
def certifications_agreges(
    current_user: User = Depends(_rh_ou_admin),
    session: Session = Depends(get_db),
) -> CertificationsAgregatOut:
    """Certificats délivrés, agrégés par compétence, méthode et format.

    Cette vue ne lit **jamais** l'espace personnel du compte connecté : les
    ressources humaines n'ont pas de certificats, l'administrateur n'a pas
    de parcours. Les volumes sont donc calculés par le serveur, et restent
    non nominatifs.
    """
    del current_user
    return CertificationsAgregatOut(**pilotage.certifications_agreges(session))


@router.get("/rh/besoins", response_model=list[TrainingNeedOut])
def besoins(
    current_user: User = Depends(_rh_ou_admin),
    session: Session = Depends(get_db),
) -> list[TrainingNeedOut]:
    """Besoins de formation agrégés, sans donnée nominative."""
    del current_user
    return [TrainingNeedOut(**besoin) for besoin in pilotage.besoins_agreges(session)]


@router.get("/rh/tendances", response_model=list[SkillTrendOut])
def tendances(
    mois: int = Query(default=6, ge=1, le=24),
    current_user: User = Depends(_rh_ou_admin),
    session: Session = Depends(get_db),
) -> list[SkillTrendOut]:
    """Niveaux moyens par compétence, mois par mois."""
    del current_user
    return [SkillTrendOut(**serie) for serie in pilotage.tendances(session, mois=mois)]


@router.get("/rh/exports", response_model=list[ExportOut])
def exports(
    current_user: User = Depends(_rh_ou_admin),
    session: Session = Depends(get_db),
) -> list[ExportOut]:
    """Exports RH proposés : tous agrégés, jamais nominatifs."""
    del current_user
    return [ExportOut(**export) for export in pilotage.exports_disponibles(session)]


@router.post("/rh/exports", response_model=ExportContentOut)
def generer_export(
    type_export: str = Query(alias="type"),
    current_user: User = Depends(_rh_ou_admin),
    session: Session = Depends(get_db),
) -> ExportContentOut:
    """Génère un export RH agrégé, prêt à télécharger."""
    del current_user
    try:
        export = pilotage.generer_export(session, type_export)
    except ValueError as error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(error),
        ) from error
    return ExportContentOut(**export)


@router.get("/rh/kpi/captures", response_model=list[KpiCaptureOut])
def captures(
    current_user: User = Depends(_rh_ou_admin),
    session: Session = Depends(get_db),
) -> list[KpiCaptureOut]:
    """Dernières photos horodatées des 13 KPI."""
    del current_user
    return [
        KpiCaptureOut(**pilotage.vue_capture(capture)) for capture in pilotage.captures(session)
    ]


@router.post("/rh/kpi/captures", response_model=KpiCaptureOut)
def capturer(
    current_user: User = Depends(_rh_ou_admin),
    session: Session = Depends(get_db),
) -> KpiCaptureOut:
    """Fige l'état actuel des 13 KPI."""
    del current_user
    return KpiCaptureOut(**pilotage.vue_capture(pilotage.capturer_kpis(session)))


@router.post("/rh/analyse-quotidienne", response_model=AnalyseQuotidienneOut)
def lancer_analyse_quotidienne(
    current_user: User = Depends(_rh_ou_admin),
    session: Session = Depends(get_db),
) -> AnalyseQuotidienneOut:
    """Dépose l'analyse quotidienne des écarts de l'entreprise.

    L'analyse est **agrégée** : tous les écarts encore ouverts sont
    regroupés en lots, et chaque lot donne lieu à un seul appel. Le service
    HTTP ne déclenche **jamais** d'appel au fournisseur : il dépose un
    travail dans la file, et c'est le worker qui le traite.

    Le compte rendu dit ce qui a été examiné, ce qui était déjà à jour, et
    — si le transfert de données réelles reste bloqué — **pourquoi** l'analyse
    n'a pas été engagée. Dans ce cas, les écarts conservent l'inférence des
    règles du serveur, qui le dit explicitement à l'écran.
    """
    del current_user
    from app.core.tenant import organisation_synthetique

    resultat = analyst.deposer_analyse_quotidienne(
        session,
        donnees_reelles=not organisation_synthetique(session),
    )
    session.commit()
    return AnalyseQuotidienneOut(
        ecarts_examines=resultat.ecarts_examines,
        ecarts_en_cache=resultat.ecarts_en_cache,
        ecarts_a_analyser=resultat.ecarts_a_analyser,
        lots=resultat.lots,
        collaborateurs_ecartes=resultat.collaborateurs_ecartes,
        jobs=list(resultat.jobs),
        bloque=resultat.bloque,
        message=resultat.message,
    )
