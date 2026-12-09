"""Espace collaborateur : profil, consentements et compétences."""

from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import employee_id_de
from app.core.db import get_db
from app.models import Skill, SkillEstimateHistory
from app.models.enums import CollectionEventType, CollectionSource
from app.schemas.profile import (
    ConsentOut,
    ConsentUpdate,
    InterviewIn,
    InterviewOut,
    ProfileOut,
    ProfileUpdate,
    PurgeReportOut,
    SkillHistoryOut,
)
from app.schemas.skills import GapOut, SkillsOverview
from app.services import analysis, collection, cv, interview
from app.services.profile import (
    UnknownProfile,
    consentement_de,
    modifier_consentement,
    modifier_profil,
    profil_complet,
)
from app.services.purge import purger_collecte
from app.services.skills import competences_du_collaborateur, ecarts_du_collaborateur

router = APIRouter(prefix="/profil", tags=["profil"])


def _vers_schema(profil) -> ProfileOut:
    return ProfileOut(
        employee_id=profil.employee_id,
        first_name=profil.first_name,
        last_name=profil.last_name,
        email=profil.email,
        department=profil.department,
        job_title=profil.job_title,
        domain=profil.domain,
        tools=list(profil.tools or []),
        goals=profil.goals,
        cv=profil.cv,
        past_trainings=list(profil.past_trainings or []),
        preferences=dict(profil.preferences or {}),
        onboarding_completed_at=profil.onboarding_completed_at,
    )


@router.get("", response_model=ProfileOut)
def lire_profil(
    employee_id: str = Depends(employee_id_de),
    session: Session = Depends(get_db),
) -> ProfileOut:
    """Profil du collaborateur connecté."""
    try:
        profil, _compte = profil_complet(session, employee_id)
    except UnknownProfile as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Profil introuvable.",
        ) from error
    return _vers_schema(profil)


@router.patch("", response_model=ProfileOut)
def modifier_le_profil(
    donnees: ProfileUpdate,
    employee_id: str = Depends(employee_id_de),
    session: Session = Depends(get_db),
) -> ProfileOut:
    """Met à jour les informations gérées par le collaborateur lui-même."""
    try:
        profil, _compte = profil_complet(session, employee_id)
    except UnknownProfile as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Profil introuvable.",
        ) from error

    modifications = donnees.model_dump(exclude_none=True)
    profil = modifier_profil(session, profil, modifications)
    return _vers_schema(profil)


@router.post("/cv", response_model=ProfileOut)
async def deposer_cv(
    fichier: UploadFile = File(...),
    employee_id: str = Depends(employee_id_de),
    session: Session = Depends(get_db),
) -> ProfileOut:
    """Enregistre le CV transmis et l'analyse côté serveur.

    Le fichier reçu fait foi : le serveur en extrait le texte, relève les
    termes qu'il contient et conserve cette analyse dans le profil. Les
    compétences citées alimentent ensuite la boucle d'analyse comme des
    **déclarations** : un CV ne prouve jamais la maîtrise.
    """
    try:
        profil, _compte = profil_complet(session, employee_id)
    except UnknownProfile as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Profil introuvable.",
        ) from error

    contenu = await fichier.read()
    if not contenu:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Le fichier transmis est vide.",
        )
    if len(contenu) > cv.TAILLE_MAX:
        maximum = cv.TAILLE_MAX // (1024 * 1024)
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"Le CV dépasse la taille maximale de {maximum} Mo.",
        )

    nom = (fichier.filename or "cv").strip() or "cv"
    try:
        analyse = cv.analyser(contenu, nom, fichier.content_type)
    except cv.CvIllisible as erreur:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(erreur),
        ) from erreur

    analyse["uploadedAt"] = datetime.now(UTC).isoformat()
    profil.cv = analyse
    session.flush()

    competences = sorted({str(item["code"]) for item in analyse["competences"]})
    collection.enregistrer_source_documentaire(
        session,
        employee_id,
        code=CollectionSource.CV,
        label="CV",
        description="Document déclaratif transmis par le collaborateur",
        event_type=CollectionEventType.PROFILE_UPDATE,
        titre=f"CV transmis — {nom}",
        detail=(
            f"{len(competences)} compétence(s) citée(s) dans le document : "
            f"{', '.join(competences) if competences else 'aucune'}."
        ),
        preuve=f"Document {nom} ({len(contenu)} octets), conservé dans le profil",
        skill_codes=competences,
        confiance=0.6,
        payload={"fileName": nom, "competences": analyse["competences"]},
    )
    # Le CV est une déclaration : elle produit une estimation prudente et un
    # écart vérifié, jamais un niveau évalué.
    analysis.declarer(session, employee_id, [str(item["terme"]) for item in analyse["competences"]])
    session.commit()
    session.refresh(profil)
    return _vers_schema(profil)


@router.get("/entretien", response_model=InterviewOut)
def lire_entretien(
    employee_id: str = Depends(employee_id_de),
    session: Session = Depends(get_db),
) -> InterviewOut:
    """Questionnaire d'entretien et dernier entretien conservé.

    Le questionnaire est servi par le serveur : c'est lui qui décide des
    thèmes et des relances. Le dernier entretien est relu depuis la base, afin
    qu'un rechargement de page ne fasse pas disparaître les réponses.
    """
    derniere = interview.derniere_session(session, employee_id)
    citations = (derniere or {}).get("citations") or []
    return InterviewOut(
        script=interview.script_public(),
        session=derniere,
        diagnostic=(derniere or {}).get("diagnostic"),
        event_id=UUID(str(derniere["id"])) if derniere else None,
        declared_skills=[str(citation.get("code", "")) for citation in citations],
    )


@router.post("/entretien", response_model=InterviewOut)
def enregistrer_entretien(
    donnees: InterviewIn,
    employee_id: str = Depends(employee_id_de),
    session: Session = Depends(get_db),
) -> InterviewOut:
    """Conserve les réponses de l'entretien et produit son diagnostic.

    Le diagnostic est **recalculé** par le serveur : un score transmis par le
    navigateur n'est jamais repris tel quel. Les compétences citées dans les
    réponses alimentent la boucle d'analyse comme des déclarations, avec la
    source `INTERVIEW` : elles ne prouvent jamais une maîtrise.
    """
    evenement, compte = interview.enregistrer(
        session, employee_id, donnees.answers, donnees.statuses
    )
    session.commit()
    session.refresh(evenement)
    return InterviewOut(
        script=interview.script_public(),
        session=interview.derniere_session(session, employee_id),
        diagnostic=compte,
        event_id=evenement.id,
        declared_skills=[str(code) for code in evenement.skill_codes],
    )


@router.get("/consentements", response_model=ConsentOut)
def lire_consentements(
    employee_id: str = Depends(employee_id_de),
    session: Session = Depends(get_db),
) -> ConsentOut:
    """État des deux consentements du collaborateur."""
    consentement = consentement_de(session, employee_id)
    return ConsentOut(
        employee_id=consentement.employee_id,
        collect=consentement.collect,
        share_with_supervisor=consentement.share_with_supervisor,
    )


@router.put("/consentements", response_model=ConsentOut)
def modifier_consentements(
    donnees: ConsentUpdate,
    employee_id: str = Depends(employee_id_de),
    session: Session = Depends(get_db),
) -> ConsentOut:
    """Suspend ou rétablit la collecte et le partage avec le superviseur."""
    consentement = modifier_consentement(
        session,
        employee_id,
        donnees.collect,
        donnees.share_with_supervisor,
        donnees.reason,
    )
    return ConsentOut(
        employee_id=consentement.employee_id,
        collect=consentement.collect,
        share_with_supervisor=consentement.share_with_supervisor,
    )


@router.get("/competences", response_model=SkillsOverview)
def lire_competences(
    employee_id: str = Depends(employee_id_de),
    session: Session = Depends(get_db),
) -> SkillsOverview:
    """Compétences et écarts du collaborateur connecté."""
    return SkillsOverview(
        employee_id=employee_id,
        skills=competences_du_collaborateur(session, employee_id),
        gaps=ecarts_du_collaborateur(session, employee_id),
    )


@router.delete("/collecte", response_model=PurgeReportOut)
def purger_les_donnees_de_collecte(
    employee_id: str = Depends(employee_id_de),
    session: Session = Depends(get_db),
) -> PurgeReportOut:
    """Purge volontaire des données de collecte du collaborateur connecté.

    La purge est irréversible pour les données de collecte : elle n'efface
    que les données brutes et ce qui n'en dérive pas (écarts d'exposition,
    estimations placeholder, historique hors vérification, notifications
    d'exposition). Les consentements, le journal d'audit, les niveaux
    vérifiés, l'historique de formation et les certificats sont conservés.

    L'opération est journalisée dans l'audit.
    """
    rapport = purger_collecte(session, employee_id)
    return PurgeReportOut(
        employee_id=rapport.employee_id,
        total_supprime=rapport.total_supprime,
        evenements_supprimes=rapport.evenements_supprimes,
        executions_supprimees=rapport.executions_supprimees,
        preuves_supprimees=rapport.preuves_supprimees,
        ecarts_supprimes=rapport.ecarts_supprimes,
        estimations_supprimees=rapport.estimations_supprimees,
        historique_supprime=rapport.historique_supprime,
        notifications_supprimees=rapport.notifications_supprimees,
        jetons_revoques=rapport.jetons_revoques,
        conservees=rapport.conservees,
    )


@router.get("/ecarts", response_model=list[GapOut])
def lire_ecarts(
    employee_id: str = Depends(employee_id_de),
    session: Session = Depends(get_db),
) -> list[GapOut]:
    """Écarts actionnables du collaborateur connecté."""
    return ecarts_du_collaborateur(session, employee_id)


@router.get("/competences/historique", response_model=list[SkillHistoryOut])
def lire_historique(
    employee_id: str = Depends(employee_id_de),
    session: Session = Depends(get_db),
) -> list[SkillHistoryOut]:
    """Historique des niveaux du collaborateur connecté.

    Chaque évolution est conservée : elle explique d'où vient le niveau
    affiché et à quoi elle est due (observation, formation, évaluation).
    """
    lignes = session.execute(
        select(SkillEstimateHistory, Skill)
        .join(Skill, Skill.id == SkillEstimateHistory.skill_id)
        .where(SkillEstimateHistory.employee_id == employee_id)
        .order_by(SkillEstimateHistory.at.desc())
    ).all()
    return [
        SkillHistoryOut(
            id=historique.id,
            at=historique.at,
            skill_code=skill.code,
            skill_label=skill.label,
            previous_level=historique.previous_level,
            new_level=historique.new_level,
            cause=historique.cause.value,
            confidence=historique.confidence,
        )
        for historique, skill in lignes
    ]
