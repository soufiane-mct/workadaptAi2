"""Espace formation : demandes, validation, progression et preuves.

Le collaborateur ne manipule que ses propres parcours ; le superviseur
décide, le serveur applique. Aucun rôle n'est lu dans le navigateur.
"""

import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import employee_id_de, require_role, require_validated_account
from app.core.db import get_db
from app.models import (
    EmployeeProfile,
    EvaluationRecord,
    Program,
    Skill,
    SkillGap,
    StepEvidence,
    TrainingProgress,
    TrainingRequest,
    User,
)
from app.models.enums import Domain, Role, TrainingRequestStatus
from app.schemas.training import (
    CapstoneIn,
    ContentAgentOut,
    CurriculumAgentOut,
    DrillAnswersIn,
    DrillQuestionVerdictOut,
    DrillVerdictOut,
    ProgramOriginOut,
    ProgramOut,
    StepEvidenceIn,
    StepEvidenceOut,
    TutorConversationOut,
    TutorMessageIn,
    TutorTurnOut,
    TrainingDecisionIn,
    TrainingProgressOut,
    TrainingRequestIn,
    TrainingRequestOut,
    UnitNotesIn,
)
from app.services import drill_scoring, training, tutor
from app.services import equipe as equipe_service
from app.services import profile as profile_service
from app.services.drill_scoring import DeckIntrouvable
from app.services.origines import programme as origine_programme
from app.services.training import (
    ConsentSuspended,
    CurriculumNonRegenerable,
    DuplicateRequest,
    InvalidTransition,
    MasteryNotReached,
    MissingUnits,
    NotInTeam,
    NotRequestOwner,
    StepNotValidated,
    TransfertIABloque,
    UnknownGap,
    UnknownRequest,
)
from app.services.verification import EvidenceItem, StepEvidenceInput

router = APIRouter(prefix="/formations", tags=["formation"])

_manager = require_role(Role.MANAGER)


def _employe(session: Session, employee_id: str) -> tuple[str, Domain]:
    """Nom et domaine métier du collaborateur propriétaire d'une demande."""
    profil = session.scalar(
        select(EmployeeProfile).where(EmployeeProfile.employee_id == employee_id)
    )
    if profil is not None:
        nom = f"{profil.first_name} {profil.last_name}".strip()
        return nom or employee_id, profil.domain or Domain.DEV
    compte = session.scalar(select(User).where(User.employee_id == employee_id))
    if compte is not None:
        return compte.full_name or employee_id, Domain.DEV
    return employee_id, Domain.DEV


def _suivi_du_parcours(
    session: Session, request: TrainingRequest
) -> tuple[int, int, int, int, int | None, bool | None]:
    """Suivi réel d'un parcours : avancement, unités, minutes, dernier score.

    Le suivi affiché par l'encadrant doit venir de la **progression
    enregistrée**, pas d'une estimation : un parcours terminé affiche 100 %,
    ses unités terminées et le temps de curriculum validé. Le dernier score
    est celui d'une épreuve **corrigée** : une épreuve en attente de
    correction n'est pas un résultat.
    """
    progression = session.scalar(
        select(TrainingProgress).where(TrainingProgress.request_id == request.id)
    )
    if progression is None:
        return (0, 0, 0, 0, None, None)

    unites = list(progression.units or [])
    terminees = sum(1 for unite in unites if unite.get("status") == "DONE")
    minutes = sum(int(unite.get("minutesSpent") or 0) for unite in unites)

    score: int | None = None
    reussi: bool | None = None
    # Dernière épreuve **corrigée** de la demande : une épreuve ouverte ou en
    # attente de correction n'est pas un résultat.
    correction = session.scalar(
        select(EvaluationRecord)
        .where(EvaluationRecord.request_id == request.id)
        .order_by(EvaluationRecord.corrected_at.desc())
        .limit(1)
    )
    if correction is not None:
        score = int(round(float(correction.score)))
        reussi = bool(correction.passed)

    return (int(progression.percent), terminees, len(unites), minutes, score, reussi)


def _vers_schema(
    session: Session, request: TrainingRequest, progress: TrainingProgress | None = None
) -> TrainingRequestOut:
    """Vue publique d'une demande de formation."""
    gap = session.get(SkillGap, request.gap_id)
    skill = session.get(Skill, gap.skill_id) if gap is not None else None
    program = session.scalar(select(Program).where(Program.request_id == request.id))
    employee_name, domain = _employe(session, request.employee_id)
    skill_code = skill.code if skill is not None else ""
    (
        pourcent,
        unites_terminees,
        unites_total,
        minutes,
        score,
        reussi,
    ) = _suivi_du_parcours(session, request)
    return TrainingRequestOut(
        id=request.id,
        employee_id=request.employee_id,
        employee_name=employee_name,
        gap_id=request.gap_id,
        skill_code=skill_code,
        skill_label=skill.label if skill is not None else "",
        subject=training.SUBJETS.get(skill_code, ""),
        objective=request.justification or "",
        domain=domain,
        format=request.format,
        level_from=gap.current_level if gap is not None else 0,
        level_to=gap.target_level if gap is not None else 0,
        status=request.status,
        justification=request.justification,
        estimated_hours=request.estimated_hours,
        supervisor_note=request.supervisor_note,
        modifications=list(request.modifications or []),
        requested_at=request.requested_at,
        decided_at=request.decided_at,
        started_at=request.started_at,
        completed_at=request.completed_at,
        program_id=program.id if program is not None else None,
        progress_percent=progress.percent if progress is not None else pourcent,
        units_done=unites_terminees,
        units_total=unites_total,
        minutes_spent=minutes,
        evaluation_score=score,
        evaluation_passed=reussi,
    )


def _progression(session: Session, request_id: uuid.UUID) -> TrainingProgressOut:
    progress = training.progression(session, request_id)
    return TrainingProgressOut(
        request_id=progress.request_id,
        employee_id=progress.employee_id,
        percent=progress.percent,
        current_unit_id=progress.current_unit_id,
        units=list(progress.units or []),
        notes=dict(progress.notes or {}),
        completed_at=progress.completed_at,
    )


def _preuve(evidence: StepEvidence) -> StepEvidenceOut:
    verification = evidence.verification or {}
    return StepEvidenceOut(
        id=evidence.id,
        request_id=evidence.request_id,
        unit_id=evidence.unit_id,
        verified=evidence.verified,
        verdict=str(verification.get("verdict", "")),
        score=int(verification.get("score", 0)),
        confidence=float(verification.get("confidence", 0)),
        checked=list(verification.get("checked", [])),
        gaps=list(verification.get("gaps", [])),
        feedback=str(verification.get("feedback", "")),
        created_at=evidence.created_at,
    )


def _lire_demande(session: Session, request_id: uuid.UUID, current_user: User) -> TrainingRequest:
    """Lit une demande : le propriétaire, ou un rôle de supervision.

    Un encadrant ne lit que les demandes de **son équipe** : une demande
    d'un collaborateur d'un autre encadrant lui est refusée, même si son
    identifiant est connu.
    """
    try:
        request = training.demande(session, request_id)
    except UnknownRequest as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Demande de formation introuvable.",
        ) from error
    if request.employee_id == current_user.employee_id:
        return request
    if current_user.role == Role.MANAGER:
        if not equipe_service.est_collaborateur(session, current_user.id, request.employee_id):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Cette demande de formation ne relève pas de votre équipe.",
            )
        return request
    if current_user.role != Role.ADMIN:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cette demande de formation ne vous appartient pas.",
        )
    return request


@router.post("/demandes", response_model=TrainingRequestOut, status_code=status.HTTP_201_CREATED)
def demander(
    donnees: TrainingRequestIn,
    employee_id: str = Depends(employee_id_de),
    session: Session = Depends(get_db),
) -> TrainingRequestOut:
    """Génère un parcours pour un écart et le soumet au superviseur.

    Le curriculum complet est produit immédiatement : le superviseur décide
    en connaissance de cause.
    """
    try:
        request = training.demander_formation(
            session,
            employee_id=employee_id,
            gap_id=donnees.gap_id,
            format=donnees.format,
            justification=donnees.justification,
        )
    except UnknownGap as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Écart introuvable.",
        ) from error
    except DuplicateRequest as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Une demande de formation est déjà en cours sur cet écart.",
        ) from error
    return _vers_schema(session, request)


@router.get("/demandes", response_model=list[TrainingRequestOut])
def lister(
    employee_id: str = Depends(employee_id_de),
    session: Session = Depends(get_db),
) -> list[TrainingRequestOut]:
    """Demandes de formation du collaborateur connecté."""
    return [
        _vers_schema(session, request)
        for request in training.demandes_du_collaborateur(session, employee_id)
    ]


@router.get("/validations", response_model=list[TrainingRequestOut])
def lister_a_valider(
    session: Session = Depends(get_db),
    current_user: User = Depends(_manager),
) -> list[TrainingRequestOut]:
    """Demandes en attente de décision : réservé à l'encadrant.

    La file ne contient que les demandes de **son équipe** : un encadrant
    ne statue jamais sur la demande d'un collaborateur d'un autre encadrant.
    """
    equipe = equipe_service.collaborateurs_de(session, current_user)
    return [
        _vers_schema(session, request) for request in training.demandes_a_valider(session, equipe)
    ]


@router.get("/equipe", response_model=list[TrainingRequestOut])
def lister_equipe(
    session: Session = Depends(get_db),
    current_user: User = Depends(_manager),
) -> list[TrainingRequestOut]:
    """Demandes de l'équipe, pour le suivi.

    Réservé à l'encadrant : la garde est appliquée côté serveur. Deux filtres
    se cumulent — l'appartenance à l'équipe de l'encadrant, et le
    consentement de partage. La file de validation, elle, reste complète au
    sein de l'équipe : l'encadrant doit pouvoir statuer sur la demande qu'il
    a reçue.
    """
    equipe = equipe_service.collaborateurs_de(session, current_user)
    return [
        _vers_schema(session, request) for request in training.demandes_partagees(session, equipe)
    ]


@router.get("/demandes/{request_id}", response_model=TrainingRequestOut)
def lire(
    request_id: uuid.UUID,
    session: Session = Depends(get_db),
    current_user: User = Depends(require_validated_account),
) -> TrainingRequestOut:
    """Détail d'une demande de formation."""
    request = _lire_demande(session, request_id, current_user)
    progress = training.progression(session, request.id)
    return _vers_schema(session, request, progress)


@router.get("/demandes/{request_id}/programme", response_model=ProgramOut)
def lire_programme(
    request_id: uuid.UUID,
    session: Session = Depends(get_db),
    current_user: User = Depends(require_validated_account),
) -> ProgramOut:
    """Curriculum complet du parcours, format compris.

    Le curriculum est servi **sans son barème** : les bonnes réponses et
    leurs explications restent côté serveur. Le collaborateur reçoit les
    questions, jamais la correction.
    """
    request = _lire_demande(session, request_id, current_user)
    program = training.programme(session, request.id)
    return ProgramOut(
        id=program.id,
        request_id=program.request_id,
        format=program.format,
        title=program.title,
        pass_score=program.pass_score,
        duration_minutes=program.duration_minutes,
        content=drill_scoring.sans_bareme(dict(program.content)),
        completion=dict(program.completion),
        version=program.version,
        origin=program.origin,
        generator_run_id=program.generator_run_id,
    )


def _origine_programme(session: Session, program: Program) -> ProgramOriginOut:
    """Origine d'un parcours, et modèle qui l'a composé.

    Le calcul est **délégué** au service de provenance : la page
    « Comment sont produits vos résultats » et cette route disent la même
    chose, et ne peuvent donc pas diverger.
    """
    return origine_programme(session, program)


@router.get("/demandes/{request_id}/programme/origine", response_model=ProgramOriginOut)
def lire_origine_programme(
    request_id: uuid.UUID,
    session: Session = Depends(get_db),
    current_user: User = Depends(require_validated_account),
) -> ProgramOriginOut:
    """Origine du parcours : règles du serveur, ou composition par un agent."""
    request = _lire_demande(session, request_id, current_user)
    program = training.programme(session, request.id)
    return _origine_programme(session, program)


@router.post(
    "/demandes/{request_id}/programme/regenerer",
    response_model=CurriculumAgentOut,
    status_code=status.HTTP_202_ACCEPTED,
)
def regenerer_programme(
    request_id: uuid.UUID,
    employee_id: str = Depends(employee_id_de),
    session: Session = Depends(get_db),
) -> CurriculumAgentOut:
    """Demande à l'agent formateur de recomposer le curriculum.

    Le service HTTP ne fait qu'échanger la demande et renvoyer un statut :
    l'appel au modèle se fait dans le **worker**, dans un processus dédié.

    Le parcours déterministe reste appliqué tant que l'agent n'a rien
    produit : une régénération demandée ne retire jamais le filet de
    sécurité.
    """
    from app.agents import trainer

    # Le serveur choisit le chemin de transfert : charge synthétique pour une
    # organisation déclarée telle, charge réelle sinon — cette dernière reste
    # soumise au consentement du collaborateur et au drapeau ZDR.
    _, donnees_reelles = profile_service.chemin_transfert_ia(session, employee_id)
    try:
        request = training.regenerer_programme(
            session,
            request_id=request_id,
            employee_id=employee_id,
            donnees_reelles=donnees_reelles,
        )
    except UnknownRequest as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Demande de formation introuvable.",
        ) from error
    except NotRequestOwner as error:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cette demande de formation ne vous appartient pas.",
        ) from error
    except CurriculumNonRegenerable as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "Le parcours de cette demande n'est plus recomposable : "
                "il est déjà commencé ou terminé."
            ),
        ) from error
    except TransfertIABloque as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(error),
        ) from error

    etat = trainer.etat(session, request.id)
    return CurriculumAgentOut(
        statut=str(etat.get("statut")),
        message=str(etat.get("message")),
        code_erreur=etat.get("code_erreur"),
        job_id=etat.get("job_id"),
        termine_le=etat.get("termine_le"),
        plan=etat.get("plan"),
    )


def _demande_du_collaborateur(
    session: Session, request_id: uuid.UUID, employee_id: str
) -> TrainingRequest:
    """Demande de formation du collaborateur connecté.

    Une demande inconnue, ou qui n'est pas la sienne, est **introuvable**
    : le collaborateur ne doit pas pouvoir deviner l'existence d'un parcours
    qui n'est pas le sien.
    """
    try:
        return training.demande_du_collaborateur(session, request_id, employee_id)
    except (UnknownRequest, NotRequestOwner) as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Demande de formation introuvable.",
        ) from error


@router.post(
    "/demandes/{request_id}/contenu-ia",
    response_model=ContentAgentOut,
    status_code=status.HTTP_202_ACCEPTED,
)
def demander_contenu_ia(
    request_id: uuid.UUID,
    employee_id: str = Depends(employee_id_de),
    session: Session = Depends(get_db),
) -> ContentAgentOut:
    """Demande à l'agent « formateur » d'écrire le contenu du parcours.

    Le service HTTP n'échange qu'avec la file de travaux : l'appel au
    modèle se fait dans le **worker**, dans un processus dédié.

    Le parcours déterministe reste appliqué tant que l'agent n'a rien
    produit : une demande de contenu ne retire jamais le filet de sécurité.
    """
    from app.agents import formateur

    request = _demande_du_collaborateur(session, request_id, employee_id)
    if request.status not in (
        TrainingRequestStatus.PENDING,
        TrainingRequestStatus.APPROVED,
        TrainingRequestStatus.CHANGES_REQUESTED,
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "Le contenu d'un parcours commencé ou terminé n'est plus "
                "réécrit : la progression créditée porterait sur un autre "
                "contenu."
            ),
        )
    if not profile_service.consentement_ia(session, employee_id):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "Le transfert vers le fournisseur IA (Groq, hors UE) n'est "
                "pas autorisé : vous n'avez pas consenti à ce transfert."
            ),
        )
    autorise, donnees_reelles = profile_service.chemin_transfert_ia(session, employee_id)
    if not autorise:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "Le transfert de données réelles vers le fournisseur IA "
                "(Groq, hors UE) reste bloqué tant que la rétention zéro du "
                "compte fournisseur n'est pas prouvée."
            ),
        )

    program = training.programme(session, request.id)
    depot = formateur.deposer_contenu(
        session,
        demande=request,
        programme=dict(program.content),
        donnees_reelles=donnees_reelles,
    )
    session.commit()

    etat = formateur.etat(session, request.id)
    return ContentAgentOut(
        statut=str(etat.get("statut")),
        message=str(etat.get("message")),
        code_erreur=etat.get("code_erreur"),
        job_id=etat.get("job_id"),
        termine_le=etat.get("termine_le"),
        contenu=etat.get("contenu"),
    )


@router.get(
    "/demandes/{request_id}/contenu-ia",
    response_model=ContentAgentOut,
)
def lire_contenu_ia(
    request_id: uuid.UUID,
    employee_id: str = Depends(employee_id_de),
    session: Session = Depends(get_db),
) -> ContentAgentOut:
    """État du contenu rédigé par l'agent pour un parcours."""
    from app.agents import formateur

    _demande_du_collaborateur(session, request_id, employee_id)
    etat = formateur.etat(session, request_id)
    return ContentAgentOut(
        statut=str(etat.get("statut")),
        message=str(etat.get("message")),
        code_erreur=etat.get("code_erreur"),
        job_id=etat.get("job_id"),
        termine_le=etat.get("termine_le"),
        contenu=etat.get("contenu"),
    )


def _unite_du_parcours(session: Session, request_id: uuid.UUID, unit_id: str) -> dict[str, Any]:
    """Unité visée dans le parcours d'une demande.

    L'unité doit exister : le serveur ne devine pas, et il n'invente pas
    de contexte pour un identifiant inconnu.
    """
    program = training.programme(session, request_id)
    unite = tutor.contexte_unite(dict(program.content), unit_id)
    if not unite:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Unité de formation introuvable dans ce parcours.",
        )
    return unite


@router.get(
    "/demandes/{request_id}/tuteur/{unit_id}",
    response_model=TutorConversationOut,
)
def lire_conversation(
    request_id: uuid.UUID,
    unit_id: str,
    employee_id: str = Depends(employee_id_de),
    session: Session = Depends(get_db),
) -> TutorConversationOut:
    """Conversation du tuteur sur une unité, et état de l'agent.

    La conversation est **conservée côté serveur** : elle survit à un
    rechargement de page, et le collaborateur la retrouve exactement là où
    il l'avait laissée.
    """
    from app.agents import tuteur as agent_tuteur

    _demande_du_collaborateur(session, request_id, employee_id)
    unite = _unite_du_parcours(session, request_id, unit_id)
    tours = tutor.historique(session, request_id, unit_id)
    etat = agent_tuteur.etat(session, request_id, unit_id)
    return TutorConversationOut(
        request_id=request_id,
        unit_id=unit_id,
        tours=[TutorTurnOut(**tutor.tour_vers_schema(tour)) for tour in tours],
        unite=unite,
        agent=etat,
        message=str(etat.get("message") or ""),
    )


@router.post(
    "/demandes/{request_id}/tuteur/{unit_id}",
    response_model=TutorConversationOut,
    status_code=status.HTTP_202_ACCEPTED,
)
def ecrire_au_tuteur(
    request_id: uuid.UUID,
    unit_id: str,
    donnees: TutorMessageIn,
    employee_id: str = Depends(employee_id_de),
    session: Session = Depends(get_db),
) -> TutorConversationOut:
    """Envoie un message au tuteur et ouvre un travail de réponse.

    Le message du collaborateur est **conservé immédiatement** : la
    conversation ne perd jamais un tour, même si la réponse échoue.

    La réponse, elle, passe par le **worker** : l'appel au modèle se fait
    dans un processus dédié, et l'interface relit la conversation.
    """
    from app.agents import tuteur as agent_tuteur

    request = _demande_du_collaborateur(session, request_id, employee_id)
    if request.status not in (
        TrainingRequestStatus.IN_PROGRESS,
        TrainingRequestStatus.COMPLETED,
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "Le tuteur n'intervient que sur un parcours commencé : "
                "commencez la formation avant de lui poser une question."
            ),
        )
    if not profile_service.consentement_ia(session, employee_id):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "Le transfert vers le fournisseur IA (Groq, hors UE) n'est "
                "pas autorisé : vous n'avez pas consenti à ce transfert."
            ),
        )
    autorise, donnees_reelles = profile_service.chemin_transfert_ia(session, employee_id)
    if not autorise:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "Le transfert de données réelles vers le fournisseur IA "
                "(Groq, hors UE) reste bloqué tant que la rétention zéro du "
                "compte fournisseur n'est pas prouvée."
            ),
        )

    unite = _unite_du_parcours(session, request_id, unit_id)
    program = training.programme(session, request_id)
    tutor.enregistrer_tour(
        session,
        request_id=request.id,
        employee_id=employee_id,
        unit_id=unit_id,
        role=tutor.ROLE_COLLABORATEUR,
        contenu=donnees.message,
    )
    session.flush()
    agent_tuteur.deposer_echange(
        session,
        demande=request,
        programme=dict(program.content),
        unit_id=unit_id,
        message=donnees.message,
        donnees_reelles=donnees_reelles,
    )
    session.commit()

    tours = tutor.historique(session, request_id, unit_id)
    etat = agent_tuteur.etat(session, request_id, unit_id)
    return TutorConversationOut(
        request_id=request_id,
        unit_id=unit_id,
        tours=[TutorTurnOut(**tutor.tour_vers_schema(tour)) for tour in tours],
        unite=unite,
        agent=etat,
        message=str(etat.get("message") or ""),
    )


@router.post(
    "/demandes/{request_id}/drills/{deck_id}/reponses",
    response_model=DrillVerdictOut,
)
def deposer_reponses_drill(
    request_id: uuid.UUID,
    deck_id: str,
    donnees: DrillAnswersIn,
    employee_id: str = Depends(employee_id_de),
    session: Session = Depends(get_db),
) -> DrillVerdictOut:
    """Corrige les réponses d'un deck de drills : la correction est serveur.

    Le navigateur n'envoie que les index choisis ; le serveur compare au
    barème conservé en base et renvoie le verdict, question par question.
    """
    try:
        verdict = training.deposer_reponses_drill(
            session,
            request_id=request_id,
            employee_id=employee_id,
            deck_id=deck_id,
            reponses=donnees.answers,
        )
    except UnknownRequest as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Demande de formation introuvable.",
        ) from error
    except NotRequestOwner as error:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cette demande de formation ne vous appartient pas.",
        ) from error
    except DeckIntrouvable as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Deck de drills introuvable dans ce parcours.",
        ) from error
    except InvalidTransition as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Le parcours n’est pas en cours : les drills ne peuvent pas être corrigés.",
        ) from error
    return DrillVerdictOut(
        deck_id=verdict.deck_id,
        score=verdict.score,
        threshold=verdict.threshold,
        passed=verdict.passed,
        answered=verdict.answered,
        total=verdict.total,
        results=[
            DrillQuestionVerdictOut(
                id=resultat.id,
                correct=resultat.correct,
                answered=resultat.answered,
                gradable=resultat.gradable,
                picked=list(resultat.picked),
                correct_indexes=list(resultat.correct_indexes),
                explanation=resultat.explanation,
            )
            for resultat in verdict.results
        ],
    )


@router.get("/demandes/{request_id}/progression", response_model=TrainingProgressOut)
def lire_progression(
    request_id: uuid.UUID,
    session: Session = Depends(get_db),
    current_user: User = Depends(require_validated_account),
) -> TrainingProgressOut:
    """Progression du collaborateur sur le parcours."""
    request = _lire_demande(session, request_id, current_user)
    return _progression(session, request.id)


@router.get("/demandes/{request_id}/preuves", response_model=list[StepEvidenceOut])
def lister_preuves(
    request_id: uuid.UUID,
    session: Session = Depends(get_db),
    current_user: User = Depends(require_validated_account),
) -> list[StepEvidenceOut]:
    """Preuves transmises pour le parcours, avec leur verdict."""
    request = _lire_demande(session, request_id, current_user)
    preuves = session.scalars(
        select(StepEvidence)
        .where(StepEvidence.request_id == request.id)
        .order_by(StepEvidence.created_at.desc())
    ).all()
    return [_preuve(preuve) for preuve in preuves]


@router.post("/demandes/{request_id}/decision", response_model=TrainingRequestOut)
def decider(
    request_id: uuid.UUID,
    donnees: TrainingDecisionIn,
    session: Session = Depends(get_db),
    current_user: User = Depends(_manager),
) -> TrainingRequestOut:
    """Décision de l'encadrant : approbation, rejet ou modification réelle.

    Réservé à l'encadrant : la garde est appliquée côté serveur. La demande
    doit relever de son équipe directe, sinon le serveur refuse — l'interface
    n'est jamais consultée pour décider.
    """
    try:
        request = training.decider_demande(
            session,
            request_id=request_id,
            decision=donnees.decision,
            actor=current_user.email,
            actor_id=current_user.id,
            encadrant_id=current_user.id,
            note=donnees.note,
            removed_unit_ids=donnees.removed_unit_ids,
            adjusted_hours=donnees.adjusted_hours,
        )
    except UnknownRequest as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Demande de formation introuvable.",
        ) from error
    except NotInTeam as error:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cette demande de formation ne relève pas de votre équipe.",
        ) from error
    except InvalidTransition as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=("Cette décision n'est pas possible dans l'état courant de la demande."),
        ) from error
    return _vers_schema(session, request)


@router.post("/demandes/{request_id}/demarrer", response_model=TrainingProgressOut)
def demarrer(
    request_id: uuid.UUID,
    employee_id: str = Depends(employee_id_de),
    session: Session = Depends(get_db),
) -> TrainingProgressOut:
    """Démarre le parcours approuvé."""
    try:
        training.demarrer_formation(session, request_id=request_id, employee_id=employee_id)
    except NotRequestOwner as error:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cette demande de formation ne vous appartient pas.",
        ) from error
    except UnknownRequest as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Demande de formation introuvable.",
        ) from error
    except InvalidTransition as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Le parcours doit être approuvé avant d’être démarré.",
        ) from error
    return _progression(session, request_id)


@router.post("/demandes/{request_id}/preuves", response_model=StepEvidenceOut)
def deposer_preuve(
    request_id: uuid.UUID,
    donnees: StepEvidenceIn,
    employee_id: str = Depends(employee_id_de),
    session: Session = Depends(get_db),
) -> StepEvidenceOut:
    """Transmet une preuve d'étape : le serveur rend le verdict.

    Une case cochée seule ne valide jamais une étape : le contrôle porte sur
    les traces produites.
    """
    entree = StepEvidenceInput(
        narrative=donnees.narrative,
        expected_minutes=30,
        duration_minutes=donnees.duration_minutes,
        kind=donnees.kind,
        steps=[
            EvidenceItem(label=item.label, done=item.done, detail=item.detail)
            for item in donnees.steps
        ],
        criteria=[
            EvidenceItem(label=item.label, done=item.done, detail=item.detail)
            for item in donnees.criteria
        ],
        decisions=[
            EvidenceItem(label=item.label, done=item.done, detail=item.detail)
            for item in donnees.decisions
        ],
        commands=list(donnees.commands),
        outputs=list(donnees.outputs),
    )
    try:
        preuve = training.deposer_preuve(
            session,
            request_id=request_id,
            employee_id=employee_id,
            unit_id=donnees.unit_id,
            evidence=entree,
        )
    except NotRequestOwner as error:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cette demande de formation ne vous appartient pas.",
        ) from error
    except UnknownRequest as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Demande de formation introuvable.",
        ) from error
    except InvalidTransition as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Le parcours n’est pas démarré ou cette étape n’existe pas.",
        ) from error
    return _preuve(preuve)


@router.post("/demandes/{request_id}/unites/{unit_id}/terminer", response_model=TrainingProgressOut)
def terminer_unite(
    request_id: uuid.UUID,
    unit_id: str,
    employee_id: str = Depends(employee_id_de),
    session: Session = Depends(get_db),
) -> TrainingProgressOut:
    """Termine une unité dont la preuve a été validée.

    Le temps crédité est la durée du curriculum de l'unité.
    """
    try:
        training.terminer_unite(
            session,
            request_id=request_id,
            employee_id=employee_id,
            unit_id=unit_id,
        )
    except NotRequestOwner as error:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cette demande de formation ne vous appartient pas.",
        ) from error
    except UnknownRequest as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Demande de formation introuvable.",
        ) from error
    except StepNotValidated as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "La preuve de cette étape n’a pas été validée : "
                "transmettez des traces vérifiables avant de la terminer."
            ),
        ) from error
    except MasteryNotReached as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Maîtrise insuffisante sur ce deck : {error.score} % pour un seuil "
                f"de {error.seuil} %. Les drills doivent être corrigés par le serveur."
            ),
        ) from error
    except InvalidTransition as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Le parcours n’est pas démarré ou cette étape n’existe pas.",
        ) from error
    return _progression(session, request_id)


@router.put("/demandes/{request_id}/unites/{unit_id}/notes", response_model=TrainingProgressOut)
def enregistrer_notes_unite(
    request_id: uuid.UUID,
    unit_id: str,
    donnees: UnitNotesIn,
    employee_id: str = Depends(employee_id_de),
    session: Session = Depends(get_db),
) -> TrainingProgressOut:
    """Enregistre les notes libres du collaborateur sur une unité.

    Les notes sont conservées par le serveur : elles relivent à la prochaine
    ouverture du parcours. Elles ne disent rien du niveau de la compétence.
    """
    try:
        training.enregistrer_notes_unite(
            session,
            request_id=request_id,
            employee_id=employee_id,
            unit_id=unit_id,
            notes=donnees.notes,
        )
    except NotRequestOwner as error:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cette demande de formation ne vous appartient pas.",
        ) from error
    except UnknownRequest as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Demande de formation introuvable.",
        ) from error
    except InvalidTransition as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Le parcours n’est pas démarré ou cette unité n’existe pas.",
        ) from error
    return _progression(session, request_id)


@router.post("/demandes/{request_id}/preuve-fin", response_model=TrainingProgressOut)
def deposer_preuve_fin(
    request_id: uuid.UUID,
    donnees: CapstoneIn,
    employee_id: str = Depends(employee_id_de),
    session: Session = Depends(get_db),
) -> TrainingProgressOut:
    """Dépose la preuve de fin du parcours."""
    try:
        training.deposer_preuve_fin(
            session,
            request_id=request_id,
            employee_id=employee_id,
            proof=donnees.proof,
        )
    except NotRequestOwner as error:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cette demande de formation ne vous appartient pas.",
        ) from error
    except UnknownRequest as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Demande de formation introuvable.",
        ) from error
    except MissingUnits as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Il reste {error.missing[0]} avant de déposer la preuve de fin.",
        ) from error
    except InvalidTransition as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Le parcours n’est pas démarré.",
        ) from error
    return _progression(session, request_id)


@router.post("/demandes/{request_id}/cloturer", response_model=TrainingRequestOut)
def cloturer(
    request_id: uuid.UUID,
    employee_id: str = Depends(employee_id_de),
    session: Session = Depends(get_db),
) -> TrainingRequestOut:
    """Clôture la formation et réinjecte la fin de parcours dans la collecte."""
    try:
        request = training.cloturer_formation(
            session, request_id=request_id, employee_id=employee_id
        )
    except NotRequestOwner as error:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cette demande de formation ne vous appartient pas.",
        ) from error
    except UnknownRequest as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Demande de formation introuvable.",
        ) from error
    except MissingUnits as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Conditions non remplies : {' · '.join(error.missing)}",
        ) from error
    except ConsentSuspended as error:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Le parcours est suspendu : rétablissez votre consentement de collecte.",
        ) from error
    except InvalidTransition as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Le parcours n’est pas démarré.",
        ) from error
    return _vers_schema(session, request)


__all__: list[Any] = ["router"]
