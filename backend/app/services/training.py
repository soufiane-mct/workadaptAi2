"""Formation côté serveur : demandes, validation, progression et preuves.

Le serveur est l'autorité du domaine Formation :

- le parcours complet est généré **avant** la validation du superviseur ;
- le superviseur approuve, modifie réellement ou rejette avec un motif
  horodaté ;
- une unité n'est terminée que si sa preuve a été vérifiée ;
- le temps crédité est la durée du curriculum de l'unité, jamais le temps
  passé à l'écran ;
- la fin de formation est réinjectée dans la collecte permanente et fait
  progresser le niveau estimé, sans clore l'écart : seule l'évaluation peut
  prouver la maîtrise.
"""

import uuid
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    CollectionEvent,
    Consent,
    DataSource,
    EmployeeProfile,
    Evidence,
    Program,
    Skill,
    SkillEstimate,
    SkillEstimateHistory,
    SkillGap,
    StepEvidence,
    TrainingProgress,
    TrainingRequest,
)
from app.models.enums import (
    AppNotificationType,
    CollectionEventType,
    CollectionSource,
    DataSourceStatus,
    Domain,
    GapBasis,
    GapLifecycle,
    ProgramOrigin,
    SkillChangeCause,
    SkillSource,
    TrainingFormat,
    TrainingRequestStatus,
)
from app.services import analysis, audit, curriculum, drill_scoring, notifications
from app.services import equipe as equipe_service
from app.services.drill_scoring import VerdictDeck
from app.services.knowledge import knowledge_for
from app.services.profile import consentement_ia, transfert_ia_autorise
from app.services.training_content import (
    BuildContext,
    apply_modification,
    build_program,
    capstone_of,
    program_units,
    unit_notions,
)
from app.services.verification import (
    EvidenceItem,
    StepEvidenceInput,
    VerificationResult,
    verify_step,
)

# Sujet de formation par compétence : il donne le fil concret du parcours.
SUBJETS: dict[str, str] = {
    "docker": "Conteneurisation d’applications",
    "cicd": "Intégration et livraison continues",
    "kubernetes": "Orchestration de conteneurs",
    "angular": "Applications Angular maintenables",
    "tests": "Stratégie de test et qualité",
    "git": "Travail collaboratif avec Git",
}

# Rythme de travail par défaut du collaborateur (heures par semaine).
HEURES_HEBDOMADAIRES = 6

# Statuts qui bloquent une nouvelle demande sur le même écart.
STATUTS_ACTIFS = (
    TrainingRequestStatus.PENDING,
    TrainingRequestStatus.APPROVED,
    TrainingRequestStatus.CHANGES_REQUESTED,
    TrainingRequestStatus.IN_PROGRESS,
)


class UnknownGap(Exception):
    """L'écart visé n'existe pas ou n'appartient pas au collaborateur."""


class UnknownRequest(Exception):
    """La demande de formation n'existe pas."""


class NotRequestOwner(Exception):
    """La demande appartient à un autre collaborateur."""


class NotInTeam(Exception):
    """La demande ne relève pas de l'équipe de l'encadrant qui la vise."""


class DuplicateRequest(Exception):
    """Une demande active existe déjà sur cet écart."""


class InvalidTransition(Exception):
    """L'action demandée n'est pas possible dans l'état courant."""


class StepNotValidated(Exception):
    """La preuve de l'étape n'a pas été validée par l'agent."""


class CurriculumNonRegenerable(Exception):
    """La demande n'est pas dans un état où le curriculum peut être recomposé.

    Un parcours **en cours** ou **terminé** n'est jamais remplacé : la
    progression déjà créditée, et les preuves déjà déposées, resteraient
    sans objet.
    """


class TransfertIABloque(Exception):
    """Le transfert vers le fournisseur IA n'est pas autorisé.

    Deux causes, distinctes et également bloquantes : le collaborateur
    n'a pas consenti au transfert vers Groq (hors Union européenne), ou la
    rétention zéro du compte n'est pas prouvée. Dans les deux cas, aucune
    donnée ne part, et le parcours déterministe reste appliqué.
    """

    #: Cause du blocage, exposée à l'interface.
    code: str = "TRANSFERT_IA_BLOQUE"

    def __init__(self, message: str, *, code: str = "TRANSFERT_IA_BLOQUE") -> None:
        super().__init__(message)
        self.code = code


class MasteryNotReached(Exception):
    """La maîtrise du deck, calculée par le serveur, est sous le seuil."""

    def __init__(self, score: int, seuil: int) -> None:
        super().__init__(f"Maîtrise insuffisante : {score} % pour un seuil de {seuil} %.")
        self.score = score
        self.seuil = seuil


class MissingUnits(Exception):
    """Le parcours n'est pas terminé : des conditions restent à remplir."""

    def __init__(self, missing: list[str]) -> None:
        super().__init__(" · ".join(missing))
        self.missing = missing


class ConsentSuspended(Exception):
    """Le consentement de collecte est retiré : le parcours est suspendu."""


def _now() -> datetime:
    return datetime.now(UTC)


def _toucher_source(session: Session, employee_id: str, code: CollectionSource, label: str) -> None:
    """Met à jour la fiche d'une source de collecte du collaborateur."""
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
            description=None,
            status=DataSourceStatus.CONNECTED,
        )
        session.add(source)
    source.last_sync = _now()
    source.records = (source.records or 0) + 1
    source.status = DataSourceStatus.CONNECTED


# --- Lecture ----------------------------------------------------------------


def gap_du_collaborateur(session: Session, employee_id: str, gap_id: uuid.UUID) -> SkillGap:
    """Écart du collaborateur connecté."""
    gap = session.get(SkillGap, gap_id)
    if gap is None or gap.employee_id != employee_id:
        raise UnknownGap()
    return gap


def demande(session: Session, request_id: uuid.UUID) -> TrainingRequest:
    """Demande de formation."""
    request = session.get(TrainingRequest, request_id)
    if request is None:
        raise UnknownRequest()
    return request


def demande_du_collaborateur(
    session: Session, request_id: uuid.UUID, employee_id: str
) -> TrainingRequest:
    """Demande de formation appartenant au collaborateur connecté."""
    request = demande(session, request_id)
    if request.employee_id != employee_id:
        raise NotRequestOwner()
    return request


def programme(session: Session, request_id: uuid.UUID) -> Program:
    """Programme généré pour une demande."""
    program = session.scalar(select(Program).where(Program.request_id == request_id))
    if program is None:
        raise UnknownRequest()
    return program


def progression(session: Session, request_id: uuid.UUID) -> TrainingProgress:
    """Progression du collaborateur sur une demande."""
    progress = session.scalar(
        select(TrainingProgress).where(TrainingProgress.request_id == request_id)
    )
    if progress is None:
        raise UnknownRequest()
    return progress


def demandes_du_collaborateur(session: Session, employee_id: str) -> list[TrainingRequest]:
    """Demandes de formation du collaborateur connecté."""
    return list(
        session.scalars(
            select(TrainingRequest)
            .where(TrainingRequest.employee_id == employee_id)
            .order_by(TrainingRequest.requested_at.desc())
        ).all()
    )


def demandes_a_valider(
    session: Session, employee_ids: list[str] | None = None
) -> list[TrainingRequest]:
    """Demandes en attente de décision de l'encadrant.

    `employee_ids` restreint la file à l'équipe de l'encadrant : c'est le
    serveur qui filtre, jamais l'interface. Sans équipe fournie, la file est
    complète (usage interne).
    """
    requete = select(TrainingRequest).where(TrainingRequest.status == TrainingRequestStatus.PENDING)
    if employee_ids is not None:
        requete = requete.where(TrainingRequest.employee_id.in_(employee_ids))
    return list(session.scalars(requete.order_by(TrainingRequest.requested_at)).all())


def demandes_de_l_equipe(
    session: Session, employee_ids: list[str] | None = None
) -> list[TrainingRequest]:
    """Demandes de formation de l'équipe, pour le suivi.

    `employee_ids` restreint la projection à l'équipe de l'encadrant.
    """
    requete = select(TrainingRequest)
    if employee_ids is not None:
        requete = requete.where(TrainingRequest.employee_id.in_(employee_ids))
    return list(session.scalars(requete.order_by(TrainingRequest.requested_at.desc())).all())


def demandes_partagees(
    session: Session, employee_ids: list[str] | None = None
) -> list[TrainingRequest]:
    """Demandes visibles par l'encadrant, consentement de partage respecté.

    Deux filtres se cumulent : l'appartenance à l'équipe de l'encadrant, et
    le consentement de partage. Le retrait du consentement suspend les
    projections nominatives vers l'encadrement. La file de validation, elle,
    reste complète **au sein de l'équipe** : l'encadrant doit pouvoir statuer
    sur la demande qu'il a reçue.
    """
    partages = {
        consentement.employee_id
        for consentement in session.scalars(
            select(Consent).where(Consent.share_with_supervisor.is_(True))
        ).all()
    }
    return [
        demande
        for demande in demandes_de_l_equipe(session, employee_ids)
        if demande.employee_id in partages
    ]


def preuves_de_unite(session: Session, request_id: uuid.UUID, unit_id: str) -> list[StepEvidence]:
    """Preuves transmises pour une unité, de la plus récente à la plus ancienne."""
    return list(
        session.scalars(
            select(StepEvidence)
            .where(
                StepEvidence.request_id == request_id,
                StepEvidence.unit_id == unit_id,
            )
            .order_by(StepEvidence.created_at.desc())
        ).all()
    )


def enregistrer_notes_unite(
    session: Session,
    *,
    request_id: uuid.UUID,
    employee_id: str,
    unit_id: str,
    notes: str,
) -> TrainingProgress:
    """Enregistre les notes libres du collaborateur sur une unité.

    Les notes sont conservées par le serveur, dans la progression : elles
    relivent à la prochaine ouverture du parcours. Elles ne disent rien du
    niveau de la compétence : seules les preuves d'un agent les font.
    """
    request = demande_du_collaborateur(session, request_id, employee_id)
    if request.status not in (TrainingRequestStatus.IN_PROGRESS, TrainingRequestStatus.COMPLETED):
        raise InvalidTransition()

    progress = progression(session, request.id)
    items = [dict(item) for item in (progress.units or [])]
    index = next(
        (position for position, item in enumerate(items) if item["unitId"] == unit_id), None
    )
    if index is None:
        raise InvalidTransition()

    items[index]["notes"] = notes
    progress.units = items
    session.commit()
    session.refresh(progress)
    return progress


# --- Génération -------------------------------------------------------------


def _domaine_du_collaborateur(session: Session, employee_id: str) -> Domain:
    """Domaine métier du collaborateur, par défaut le développement."""
    profil = session.scalar(
        select(EmployeeProfile).where(EmployeeProfile.employee_id == employee_id)
    )
    if profil is not None and profil.domain is not None:
        return profil.domain
    return Domain.DEV


def _sujet(skill_code: str, skill_label: str) -> str:
    return SUBJETS.get(skill_code, f"{skill_label} appliqué au poste")


def _unites_vierges(program: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        {"unitId": unit["id"], "status": "LOCKED", "minutesSpent": 0}
        for unit in program_units(program)
    ]


def demander_formation(
    session: Session,
    *,
    employee_id: str,
    gap_id: uuid.UUID,
    format: TrainingFormat,
    justification: str | None = None,
    commit: bool = True,
) -> TrainingRequest:
    """Génère un parcours complet pour un écart et le soumet au superviseur.

    Le programme est immédiatement disponible en lecture : rien n'est caché,
    le superviseur voit tout le curriculum avant de décider.

    `commit=False` permet d'enchaîner la création dans une transaction plus
    large (une remédiation ouverte après un échec d'évaluation, par exemple).
    """
    gap = gap_du_collaborateur(session, employee_id, gap_id)
    skill = session.get(Skill, gap.skill_id)
    if skill is None:
        raise UnknownGap()
    if gap.basis == GapBasis.EXPOSITION:
        # Une exposition n'est pas un déficit : elle ne justifie aucun
        # parcours. Seule une évaluation peut ouvrir une demande de
        # formation, et donc un écart vérifié.
        raise UnknownGap()

    active = session.scalar(
        select(TrainingRequest).where(
            TrainingRequest.gap_id == gap.id,
            TrainingRequest.status.in_(STATUTS_ACTIFS),
        )
    )
    if active is not None:
        raise DuplicateRequest()

    request = TrainingRequest(
        employee_id=employee_id,
        gap_id=gap.id,
        format=format,
        status=TrainingRequestStatus.PENDING,
        justification=justification,
        estimated_hours=0,
    )
    session.add(request)
    session.flush()

    subject = _sujet(skill.code, skill.label)
    contexte = BuildContext(
        request_id=str(request.id),
        format=format,
        skill_code=skill.code,
        skill_label=skill.label,
        subject=subject,
        domain=_domaine_du_collaborateur(session, employee_id),
        level_from=gap.current_level,
        level_to=gap.target_level,
        weekly_hours=HEURES_HEBDOMADAIRES,
    )
    pack = knowledge_for(skill.code, skill.label, subject, contexte.domain)
    program = build_program(contexte, pack)
    unites = program_units(program)

    session.add(
        Program(
            request_id=request.id,
            format=format,
            title=program["title"],
            content=program,
            pass_score=int(program["completion"]["passScore"]),
            duration_minutes=sum(unit["minutes"] for unit in unites),
            completion=program["completion"],
            version=1,
        )
    )
    request.estimated_hours = float(program["estimatedHours"])

    session.add(
        TrainingProgress(
            request_id=request.id,
            employee_id=employee_id,
            percent=0,
            current_unit_id=None,
            units=_unites_vierges(program),
            notes={"capstoneSubmitted": False, "capstoneValidated": False},
        )
    )

    # Un écart déjà repris ne redescend jamais au statut « reconnu » : ouvrir
    # une nouvelle demande (remédiation après un échec, approfondissement après
    # une réussite partielle) confirme la reprise, elle ne l'efface pas.
    if gap.status not in (
        GapLifecycle.EN_FORMATION,
        GapLifecycle.PARTIELLEMENT_RESOLU,
        GapLifecycle.TOUJOURS_OUVERT,
    ):
        gap.status = GapLifecycle.RECONNU

    notifications.notifier(
        session,
        employee_id=employee_id,
        type=AppNotificationType.TRAINING_SUBMITTED,
        title=f"Parcours généré : {program['title']}",
        message=(
            f"{format.value} · {program['estimatedHours']} h · "
            f"{program['estimatedDays']} jours · {len(unites)} unités. "
            "En attente de validation du superviseur."
        ),
        audience=["MANAGER", "EMPLOYEE"],
        link=f"/app/validations/{request.id}",
    )
    audit.journaliser(
        session,
        actor="Agent de conception pédagogique",
        action="Génération de parcours",
        target=str(request.id),
        detail=(
            f"{program['title']} — {format.value}, {program['estimatedHours']} h, "
            f"{len(unites)} unités, généré avant validation."
        ),
        employee_id=employee_id,
    )

    if commit:
        session.commit()
        session.refresh(request)
    return request


# --- Composition du curriculum par un agent --------------------------------

#: États dans lesquels un curriculum peut être recomposé par un agent.
#: Un parcours **en cours** ou **terminé** n'est jamais remplacé : la
#: progression créditée et les preuves déposées resteraient sans objet.
ETATS_REGENERABLES = (
    TrainingRequestStatus.PENDING,
    TrainingRequestStatus.CHANGES_REQUESTED,
    TrainingRequestStatus.APPROVED,
)


def _contexte_de(session: Session, request: TrainingRequest) -> BuildContext:
    """Contexte de construction du parcours d'une demande.

    Il est reconstruit à partir de l'écart et de la compétence : c'est la
    même source que celle qui a servi à écrire le parcours d'origine.
    """
    gap = session.get(SkillGap, request.gap_id)
    skill = session.get(Skill, gap.skill_id) if gap is not None else None
    if gap is None or skill is None:
        raise UnknownRequest()
    return BuildContext(
        request_id=str(request.id),
        format=request.format,
        skill_code=skill.code,
        skill_label=skill.label,
        subject=_sujet(skill.code, skill.label),
        domain=_domaine_du_collaborateur(session, request.employee_id),
        level_from=gap.current_level,
        level_to=gap.target_level,
        weekly_hours=HEURES_HEBDOMADAIRES,
    )


def regenerer_programme(
    session: Session,
    *,
    request_id: uuid.UUID,
    employee_id: str,
    donnees_reelles: bool = True,
    commit: bool = True,
) -> TrainingRequest:
    """Dépose le travail de composition du curriculum dans la file.

    Le service HTTP ne fait qu'échanger une demande et renvoyer un statut :
    l'appel au modèle se fait dans le **worker**, dans un processus dédié.

    Le parcours déterministe reste en place tant que l'agent n'a rien
    produit : une régénération demandée ne retire jamais le filet de
    sécurité.
    """
    request = demande_du_collaborateur(session, request_id, employee_id)
    if request.status not in ETATS_REGENERABLES:
        raise CurriculumNonRegenerable()

    # Le transfert vers Groq est un accord **distinct** : son absence
    # bloque la régénération avant même le dépôt du travail.
    if not consentement_ia(session, employee_id):
        raise TransfertIABloque(
            "Le transfert de données vers le fournisseur IA (Groq, hors UE) "
            "n'est pas autorisé pour ce collaborateur.",
            code="CONSENTEMENT_IA_RETIRE",
        )
    if donnees_reelles and not transfert_ia_autorise(session, employee_id):
        raise TransfertIABloque(
            "Le transfert de données réelles vers le fournisseur IA (Groq, "
            "hors UE) reste bloqué tant que la rétention zéro du compte n'est "
            "pas prouvée.",
            code="DONNEES_REELLES_BLOQUEES",
        )

    program = programme(session, request.id)
    from app.agents import trainer

    trainer.deposer_regeneration(
        session,
        demande=request,
        programme=dict(program.content),
        donnees_reelles=donnees_reelles,
    )

    if commit:
        session.commit()
        session.refresh(request)
    return request


def appliquer_plan(
    session: Session,
    *,
    request_id: uuid.UUID,
    plan: dict[str, Any],
    run_id: uuid.UUID,
) -> Program:
    """Applique un plan d'agent au parcours d'une demande.

    Le plan a déjà passé le **schéma strict**. Il est ici soumis aux
    **invariants du domaine** : ancres connues, durée suffisante, unités
    suffisantes, raison par unité, cohérence avec l'écart.

    Un plan invalide lève `CurriculumInvalide` : le parcours déterministe
    reste alors en place, et le collaborateur voit pourquoi l'agent n'a
    rien produit.
    """
    request = demande(session, request_id)
    program = programme(session, request.id)
    ctx = _contexte_de(session, request)
    contenu = dict(program.content)

    ancres = curriculum.ancres_du_programme(contenu)
    minutes_cible = curriculum.minutes_cible_du_programme(contenu)
    #: Les niveaux du produit sont des **pourcentages** : l'écart à couvrir
    #: est donc une différence de points, pas une différence de rangs.
    ecart_niveau = max(0, ctx.level_to - ctx.level_from)

    curriculum.valider_plan(
        plan,
        ancres,
        minutes_cible=minutes_cible,
        unites_minimales=curriculum.UNITES_MINIMALES,
        ecart_niveau=ecart_niveau,
    )
    nouveau = curriculum.assembler_programme(contenu, plan, ancres, ctx=ctx)
    unites = program_units(nouveau)

    program.content = nouveau
    program.title = nouveau["title"]
    program.duration_minutes = sum(unit["minutes"] for unit in unites)
    program.completion = nouveau["completion"]
    program.version += 1
    program.origin = ProgramOrigin.AGENT
    program.generator_run_id = run_id

    request.estimated_hours = float(nouveau["estimatedHours"])

    # La progression repart à zéro : les unités ont changé, les preuves
    # déjà déposées ne portaient plus sur les mêmes contenus.
    progress = progression(session, request.id)
    progress.units = _unites_vierges(nouveau)
    progress.percent = 0
    progress.current_unit_id = None
    progress.notes = {"capstoneSubmitted": False, "capstoneValidated": False}
    progress.completed_at = None

    notifications.notifier(
        session,
        employee_id=request.employee_id,
        type=AppNotificationType.TRAINING_SUBMITTED,
        title=f"Curriculum recomposé : {nouveau['title']}",
        message=(
            f"{request.format.value} · {nouveau['estimatedHours']} h · "
            f"{len(unites)} unités, composées par l'agent et validées par le "
            "serveur. En attente de validation du superviseur."
        ),
        audience=["MANAGER", "EMPLOYEE"],
        link=f"/app/validations/{request.id}",
    )
    audit.journaliser(
        session,
        actor="Agent formateur (composition du curriculum)",
        action="Recomposition du parcours",
        target=str(request.id),
        detail=(
            f"{nouveau['title']} — {len(unites)} unités, "
            f"{nouveau['estimatedHours']} h, version {program.version}."
        ),
        employee_id=request.employee_id,
    )
    return program


# --- Contenu pédagogique rédigé par un agent --------------------------------


def appliquer_contenu(
    session: Session,
    *,
    request_id: uuid.UUID,
    contenu: dict[str, Any],
    run_id: uuid.UUID,
) -> Program:
    """Applique un contenu d'agent au parcours d'une demande.

    Le contenu a déjà passé le **schéma strict**. Il est ici soumis aux
    **invariants du domaine** : unités connues, couverture complète, raison
    par unité.

    Le parcours conserve ses **décisions** : durée, seuil, critères de
    fin, volume. Seul le **texte** change — et le changement est-versionné,
    comme toute modification d'un parcours.

    Un contenu invalide lève `CurriculumInvalide` : le parcours déterministe
    reste alors en place, et le collaborateur voit pourquoi l'agent n'a
    rien produit.
    """
    request = demande(session, request_id)
    program = programme(session, request.id)
    contenu_courant = dict(program.content)

    modele = None
    from app.services import inference

    modele = inference.modele_de(session, run_id)

    nouveau = curriculum.assembler_contenu_ia(
        contenu_courant,
        contenu,
        model=modele,
        run_id=str(run_id),
    )
    unites = program_units(nouveau)

    program.content = nouveau
    program.title = nouveau["title"]
    program.duration_minutes = sum(unit["minutes"] for unit in unites)
    program.completion = nouveau["completion"]
    program.version += 1
    program.origin = ProgramOrigin.AGENT
    program.generator_run_id = run_id

    notifications.notifier(
        session,
        employee_id=request.employee_id,
        type=AppNotificationType.TRAINING_SUBMITTED,
        title=f"Contenu pédagogique enrichi : {nouveau['title']}",
        message=(
            f"{request.format.value} · le contenu des {len(unites)} unités a "
            "été rédigé pour vous et validé par le serveur. Les seuils, les "
            "critères et les durées sont inchangés."
        ),
        audience=["MANAGER", "EMPLOYEE"],
        link=f"/app/formations/{request.id}",
    )
    audit.journaliser(
        session,
        actor="Agent formateur (contenu pédagogique)",
        action="Rédaction du contenu pédagogique",
        target=str(request.id),
        detail=(
            f"{len(unites)} unité(s) enrichies, version {program.version}, "
            f"modèle {modele or 'non renseigné'}."
        ),
        employee_id=request.employee_id,
    )
    return program


# --- Décision du superviseur ------------------------------------------------


def decider_demande(
    session: Session,
    *,
    request_id: uuid.UUID,
    decision: str,
    actor: str,
    actor_id: uuid.UUID | None = None,
    encadrant_id: uuid.UUID | None = None,
    note: str = "",
    removed_unit_ids: list[str] | None = None,
    adjusted_hours: float | None = None,
) -> TrainingRequest:
    """Décision de l'encadrant sur une demande de formation.

    `decision` vaut `APPROVE`, `REJECT` ou `CHANGES`. La modification est
    réelle : des unités peuvent être retirées et la durée ajustée.

    `encadrant_id` identifie l'encadrant qui décide : la demande doit
    relever de son équipe directe. Sans cet identifiant, aucun contrôle
    d'appartenance n'est appliqué (usage interne du service).
    """
    request = demande(session, request_id)
    if encadrant_id is not None and not equipe_service.est_collaborateur(
        session, encadrant_id, request.employee_id
    ):
        raise NotInTeam()
    if request.status != TrainingRequestStatus.PENDING:
        raise InvalidTransition()

    retrait = removed_unit_ids or []
    motif = note.strip()

    if decision == "REJECT":
        if not motif:
            raise InvalidTransition()
        request.status = TrainingRequestStatus.REJECTED
        request.supervisor_note = motif
        request.decided_at = _now()
        request.supervisor_id = actor_id
        gap = session.get(SkillGap, request.gap_id)
        if gap is not None:
            gap.status = GapLifecycle.NOUVEAU
            gap.resolved_at = None
        skill = session.get(Skill, gap.skill_id) if gap is not None else None
        notifications.notifier(
            session,
            employee_id=request.employee_id,
            type=AppNotificationType.TRAINING_REJECTED,
            title=f"Parcours rejeté : {skill.label if skill is not None else ''}".strip(),
            message=f"Motif : {motif}",
            audience=["EMPLOYEE"],
            link=f"/app/ecarts/{request.gap_id}",
        )
        audit.journaliser(
            session,
            actor=actor,
            action="Rejet de parcours",
            target=str(request.id),
            detail=motif,
            employee_id=request.employee_id,
        )
        session.commit()
        session.refresh(request)
        return request

    if decision == "CHANGES":
        if not motif:
            raise InvalidTransition()
        program = programme(session, request.id)
        contenu = dict(program.content)
        mis_a_jour = apply_modification(contenu, retrait, adjusted_hours)
        if not program_units(mis_a_jour):
            audit.journaliser(
                session,
                actor=actor,
                action="Modification refusée",
                target=str(request.id),
                detail=(
                    "Le retrait de toutes les unités est refusé : un parcours doit "
                    "conserver au moins une unité."
                ),
                employee_id=request.employee_id,
            )
            session.commit()
            raise InvalidTransition()

        unites = program_units(mis_a_jour)
        program.content = mis_a_jour
        program.title = mis_a_jour["title"]
        program.duration_minutes = sum(unit["minutes"] for unit in unites)
        program.completion = mis_a_jour["completion"]
        program.version += 1
        request.estimated_hours = float(mis_a_jour["estimatedHours"])
        request.status = TrainingRequestStatus.CHANGES_REQUESTED
        request.supervisor_note = motif
        request.decided_at = _now()
        request.supervisor_id = actor_id
        request.modifications = [
            {
                "at": _now().isoformat(),
                "note": motif,
                "removedUnits": retrait,
                "adjustedHours": adjusted_hours,
            }
        ]
        progress = progression(session, request.id)
        progress.units = _unites_vierges(mis_a_jour)
        progress.percent = 0
        progress.current_unit_id = None
        progress.notes = {"capstoneSubmitted": False, "capstoneValidated": False}
        notifications.notifier(
            session,
            employee_id=request.employee_id,
            type=AppNotificationType.CHANGES_REQUESTED,
            title=f"Modification demandée : {request.estimated_hours} h",
            message=(
                f"{len(retrait)} unité(s) retirée(s). Le parcours passe à "
                f"{mis_a_jour['estimatedHours']} h. Motif : {motif}"
            ),
            audience=["EMPLOYEE"],
            link=f"/app/formations/{request.id}",
        )
        audit.journaliser(
            session,
            actor=actor,
            action="Modification de parcours",
            target=str(request.id),
            detail=(
                f"{len(retrait)} unité(s) retirée(s), durée "
                f"{mis_a_jour['estimatedHours']} h. {motif}"
            ),
            employee_id=request.employee_id,
        )
        session.commit()
        session.refresh(request)
        return request

    if decision != "APPROVE":
        raise InvalidTransition()

    request.status = TrainingRequestStatus.APPROVED
    request.supervisor_note = motif or "Parcours approuvé après revue du curriculum complet."
    request.decided_at = _now()
    request.supervisor_id = actor_id
    program = programme(session, request.id)
    notifications.notifier(
        session,
        employee_id=request.employee_id,
        type=AppNotificationType.TRAINING_APPROVED,
        title=f"Parcours approuvé : {program.title}",
        message=(f"{program.title} est prêt. Vous pouvez démarrer quand vous le souhaitez."),
        audience=["EMPLOYEE"],
        link=f"/app/formations/{request.id}",
    )
    audit.journaliser(
        session,
        actor=actor,
        action="Validation de parcours",
        target=str(request.id),
        detail=request.supervisor_note,
        employee_id=request.employee_id,
    )
    session.commit()
    session.refresh(request)
    return request


# --- Exécution --------------------------------------------------------------


def demarrer_formation(
    session: Session, *, request_id: uuid.UUID, employee_id: str
) -> TrainingProgress:
    """Démarre le parcours approuvé et met l'écart en formation."""
    request = demande_du_collaborateur(session, request_id, employee_id)
    if request.status not in (
        TrainingRequestStatus.APPROVED,
        TrainingRequestStatus.CHANGES_REQUESTED,
    ):
        raise InvalidTransition()

    program = programme(session, request.id)
    progress = progression(session, request.id)
    # Les unités sont recopiées : une colonne JSON ne détecte pas une
    # modification faite dans les dictionnaires déjà chargés.
    unites = [dict(item) for item in (progress.units or [])]
    for index, unite in enumerate(unites):
        unite["status"] = "AVAILABLE" if index == 0 else "LOCKED"
    progress.units = unites
    progress.current_unit_id = unites[0]["unitId"] if unites else None
    progress.notes = {**(progress.notes or {}), "startedAt": _now().isoformat()}

    request.status = TrainingRequestStatus.IN_PROGRESS
    request.started_at = _now()
    if request.decided_at is None:
        request.decided_at = _now()

    gap = session.get(SkillGap, request.gap_id)
    if gap is not None:
        gap.status = GapLifecycle.EN_FORMATION
        gap.request_id = request.id

    notifications.notifier(
        session,
        employee_id=employee_id,
        type=AppNotificationType.TRAINING_STARTED,
        title=f"Formation démarrée : {program.title}",
        message=(
            f"{len(unites)} unités, {request.estimated_hours} h estimées. "
            "La collecte continue pendant la formation."
        ),
        audience=["EMPLOYEE", "MANAGER"],
        link=f"/app/formations/{request.id}",
    )
    audit.journaliser(
        session,
        actor="Agent de formation",
        action="Démarrage de formation",
        target=str(request.id),
        detail=f"{program.title} démarré, {len(unites)} unités à réaliser.",
        employee_id=employee_id,
    )
    session.commit()
    session.refresh(progress)
    return progress


def deposer_reponses_drill(
    session: Session,
    *,
    request_id: uuid.UUID,
    employee_id: str,
    deck_id: str,
    reponses: Mapping[str, Any],
) -> VerdictDeck:
    """Corrige les réponses d'un deck de drills et conserve le verdict.

    La correction est **serveur** : le barème du curriculum reste en base et
    ne part jamais dans le navigateur. Le verdict conservé fait autorité
    pour la preuve de l'étape : le collaborateur ne peut pas déclarer une
    réponse juste que le serveur n'a pas validée.
    """
    request = demande_du_collaborateur(session, request_id, employee_id)
    if request.status != TrainingRequestStatus.IN_PROGRESS:
        raise InvalidTransition()

    program = programme(session, request.id)
    verdict = drill_scoring.score_deck(dict(program.content), deck_id, reponses)

    progress = progression(session, request.id)
    notes = dict(progress.notes or {})
    resultats = dict(notes.get("drillResults") or {})
    resultats[verdict.deck_id] = verdict.as_dict()
    notes["drillResults"] = resultats
    progress.notes = notes

    audit.journaliser(
        session,
        actor="Serveur de correction",
        action="Correction d’un deck de drills",
        target=str(request.id),
        detail=(
            f"Deck {verdict.deck_id} — {verdict.score} % pour un seuil de "
            f"{verdict.threshold} % ({verdict.answered}/{verdict.total} drills corrigés)."
        ),
        employee_id=employee_id,
    )

    session.commit()
    session.refresh(progress)
    return verdict


def _preuve_de_drill(
    session: Session,
    request_id: uuid.UUID,
    deck: dict[str, Any],
    evidence: StepEvidenceInput,
) -> StepEvidenceInput:
    """Remplace les critères d'un deck par le verdict de correction serveur.

    Les critères transmis par le collaborateur sont écartés : seul compte
    ce que le serveur a effectivement corrigé. Une réponse fausse n'est pas
    couverte, donc elle ne crédite aucun point de critère.
    """
    progress = progression(session, request_id)
    verdict = drill_scoring.resultat_conserve(progress.notes, str(deck.get("id")))
    if verdict is None:
        raise InvalidTransition()

    resultats = {
        str(item.get("id")): item for item in verdict.get("results") or [] if isinstance(item, dict)
    }
    questions = {
        str(item.get("id")): item for item in deck.get("drills") or [] if isinstance(item, dict)
    }

    criteres: list[EvidenceItem] = []
    for identifiant, resultat in resultats.items():
        if not resultat.get("gradable"):
            continue
        question = questions.get(identifiant, {})
        correct = bool(resultat.get("correct"))
        explanation = str(resultat.get("explanation") or "")
        criteres.append(
            EvidenceItem(
                label=str(question.get("prompt") or identifiant),
                done=correct,
                detail=(
                    f"Réponse validée par le serveur de correction. {explanation}".strip()
                    if correct
                    else ""
                ),
            )
        )
    if not criteres:
        raise InvalidTransition()

    return StepEvidenceInput(
        narrative=evidence.narrative,
        expected_minutes=evidence.expected_minutes,
        duration_minutes=evidence.duration_minutes,
        steps=evidence.steps,
        criteria=criteres,
        decisions=evidence.decisions,
        commands=evidence.commands,
        outputs=evidence.outputs,
        kind=evidence.kind,
    )


def _verdict_sous_seuil(
    verification: VerificationResult,
    score: int,
    seuil: int,
) -> VerificationResult:
    """Verdict d'une étape dont la maîtrise server-side est sous le seuil."""
    return VerificationResult(
        verdict="INCOMPLET",
        score=verification.score,
        confidence=verification.confidence,
        checked=verification.checked,
        gaps=[
            *verification.gaps,
            f"Maîtrise du deck insuffisante : {score} % pour un seuil de {seuil} %.",
        ],
        feedback=(
            f"Maîtrise insuffisante : {score} % pour un seuil de {seuil} %. "
            "Reprenez les drills manqués avant de déposer une nouvelle preuve."
        ),
        reviewed=verification.reviewed,
        agent=verification.agent,
    )


def deposer_preuve(
    session: Session,
    *,
    request_id: uuid.UUID,
    employee_id: str,
    unit_id: str,
    evidence: StepEvidenceInput,
) -> StepEvidence:
    """Transmet une preuve d'étape et enregistre le verdict de l'agent."""
    request = demande_du_collaborateur(session, request_id, employee_id)
    if request.status != TrainingRequestStatus.IN_PROGRESS:
        raise InvalidTransition()

    program = programme(session, request.id)
    unite = next((unit for unit in program_units(program.content) if unit["id"] == unit_id), None)
    if unite is None:
        raise InvalidTransition()

    # Le temps attendu est celui du curriculum : le client ne peut pas l'inflater.
    evidence.expected_minutes = int(unite["minutes"])

    # Un deck de drills se prouve par la correction **serveur** : les
    # critères transmis par le collaborateur sont remplacés par le verdict
    # conservé. Sans correction serveur, aucune preuve n'est recevable.
    deck = drill_scoring.deck(dict(program.content), unit_id)
    if deck is not None:
        evidence = _preuve_de_drill(session, request.id, deck, evidence)

    verification = verify_step(
        unit_title=unite["title"],
        notions=unit_notions(program.content, unit_id),
        evidence=evidence,
    )

    if deck is not None:
        progress = progression(session, request.id)
        verdict = drill_scoring.resultat_conserve(progress.notes, unit_id) or {}
        score = int(verdict.get("score") or 0)
        seuil = int(verdict.get("threshold") or drill_scoring.SEUIL_DEFAUT)
        if score < seuil:
            verification = _verdict_sous_seuil(verification, score, seuil)

    trace = StepEvidence(
        request_id=request.id,
        employee_id=employee_id,
        unit_id=unit_id,
        verification=verification.as_dict(),
        verified=verification.verdict == "VALIDE",
    )
    session.add(trace)
    # L'identifiant de la preuve est nécessaire pour dédupliquer l'événement
    # de collecte : deux proofs du même score restent deux événements distincts.
    session.flush()

    evenement = CollectionEvent(
        employee_id=employee_id,
        event_id=f"sv-{trace.id}",
        source=CollectionSource.TRAINING_STEP,
        event_type=CollectionEventType.STEP_VERIFICATION,
        occurred_at=_now(),
        label=(
            f"Étape {'validée' if verification.verdict == 'VALIDE' else 'renvoyée'} "
            f"— {unite['title']}"
        ),
        detail=(
            f"Preuve vérifiée par l’agent ({verification.score}/100)."
            if verification.verdict == "VALIDE"
            else (
                f"Preuve insuffisante ({verification.score}/100) : "
                f"{len(verification.gaps)} point(s) bloquant(s) signalés."
            )
        ),
        skill_codes=[],
        observed=True,
        confidence=verification.confidence,
        proof=f"Vérification d’étape {unit_id}",
        payload=verification.as_dict(),
    )
    session.add(evenement)
    _toucher_source(session, employee_id, CollectionSource.TRAINING_STEP, "Vérification d’étape")

    audit.journaliser(
        session,
        actor=verification.agent,
        action="Vérification d’une preuve d’étape",
        target=str(request.id),
        detail=(
            f"{unite['title']} — verdict {verification.verdict} "
            f"({verification.score}/100). {len(verification.gaps)} gap(s)."
        ),
        employee_id=employee_id,
    )

    if verification.verdict != "VALIDE":
        notifications.notifier(
            session,
            employee_id=employee_id,
            type=AppNotificationType.TRAINING_STEP_REJECTED,
            title=(
                f"Étape renvoyée : {unite['title']}"
                if verification.verdict == "REJETE"
                else f"Étape incomplète : {unite['title']}"
            ),
            message=verification.feedback,
            audience=["EMPLOYEE"],
            link=f"/app/formations/{request.id}",
        )

    session.commit()
    session.refresh(trace)
    return trace


def terminer_unite(
    session: Session,
    *,
    request_id: uuid.UUID,
    employee_id: str,
    unit_id: str,
    notes: str | None = None,
) -> TrainingProgress:
    """Termine une unité dont la preuve a été validée.

    Le temps crédité est la durée du curriculum de l'unité : le temps réellement
    passé à l'écran ne crédite rien, il est seulement tracé.
    """
    request = demande_du_collaborateur(session, request_id, employee_id)
    if request.status != TrainingRequestStatus.IN_PROGRESS:
        raise InvalidTransition()

    program = programme(session, request.id)
    unites = program_units(program.content)
    definition = next((unit for unit in unites if unit["id"] == unit_id), None)
    if definition is None:
        raise InvalidTransition()

    progress = progression(session, request.id)
    items = [dict(item) for item in (progress.units or [])]
    index = next(
        (position for position, item in enumerate(items) if item["unitId"] == unit_id), None
    )
    if index is None:
        raise InvalidTransition()
    if items[index].get("status") == "DONE":
        return progress

    # Un deck de drills n'est terminé que si le serveur a corrigé les
    # réponses **et** que la maîtrise atteinte dépasse le seuil du deck.
    deck = drill_scoring.deck(dict(program.content), unit_id)
    if deck is not None:
        verdict = drill_scoring.resultat_conserve(progress.notes, unit_id) or {}
        score = int(verdict.get("score") or 0)
        seuil = int(verdict.get("threshold") or drill_scoring.SEUIL_DEFAUT)
        if not bool(verdict.get("passed")):
            raise MasteryNotReached(score, seuil)

    preuves = preuves_de_unite(session, request.id, unit_id)
    if not preuves or not preuves[0].verified:
        raise StepNotValidated()

    credited = int(definition["minutes"])
    items[index].update(
        {
            "status": "DONE",
            "completedAt": _now().isoformat(),
            "minutesSpent": credited,
            "checkpointPassed": True,
            "notes": notes if notes is not None else items[index].get("notes"),
        }
    )
    if index + 1 < len(items) and items[index + 1].get("status") == "LOCKED":
        items[index + 1]["status"] = "AVAILABLE"
        progress.current_unit_id = items[index + 1]["unitId"]
    else:
        progress.current_unit_id = None

    progress.units = items
    progress.percent = _pourcentage(items)

    if all(item.get("status") == "DONE" for item in items):
        notifications.notifier(
            session,
            employee_id=employee_id,
            type=AppNotificationType.TRAINING_MILESTONE,
            title="Toutes les unités sont terminées",
            message=(f"Il reste la preuve de fin : {capstone_of(program.content)['title']}."),
            audience=["EMPLOYEE"],
            link=f"/app/formations/{request.id}",
        )

    session.commit()
    session.refresh(progress)
    return progress


def deposer_preuve_fin(
    session: Session, *, request_id: uuid.UUID, employee_id: str, proof: str
) -> TrainingProgress:
    """Dépose et valide la preuve de fin du parcours."""
    request = demande_du_collaborateur(session, request_id, employee_id)
    if request.status != TrainingRequestStatus.IN_PROGRESS:
        raise InvalidTransition()

    texte = proof.strip()
    if len(texte) < 20:
        raise InvalidTransition()

    program = programme(session, request.id)
    progress = progression(session, request.id)
    manquantes = [item["unitId"] for item in (progress.units or []) if item.get("status") != "DONE"]
    if manquantes:
        raise MissingUnits([f"{len(manquantes)} unité(s) non terminée(s)"])

    progress.notes = {
        **(progress.notes or {}),
        "capstoneSubmitted": True,
        "capstoneValidated": True,
        "capstoneProof": texte,
    }
    audit.journaliser(
        session,
        actor="Agent de formation",
        action="Preuve de fin déposée",
        target=str(request.id),
        detail=f"{capstone_of(program.content)['title']} — {texte[:120]}",
        employee_id=employee_id,
    )
    session.commit()
    session.refresh(progress)
    return progress


def _pourcentage(items: list[dict[str, Any]]) -> int:
    termines = sum(1 for item in items if item.get("status") == "DONE")
    total = len(items) or 1
    return round(termines / total * 100)


def conditions_de_fin(session: Session, request: TrainingRequest) -> list[str]:
    """Conditions de fin encore manquantes pour un parcours."""
    program = programme(session, request.id)
    progress = progression(session, request.id)
    criteria = program.completion
    missing: list[str] = []

    manquantes = [item for item in (progress.units or []) if item.get("status") != "DONE"]
    if manquantes:
        missing.append(f"{len(manquantes)} unité(s) non terminée(s)")

    if criteria.get("requireAllCheckpoints"):
        echecs = [
            item
            for item in (progress.units or [])
            if item.get("status") == "DONE" and item.get("checkpointPassed") is False
        ]
        if echecs:
            missing.append(f"{len(echecs)} point(s) de contrôle formatif(s) non validé(s)")

    minutes = sum(int(item.get("minutesSpent") or 0) for item in (progress.units or []))
    minimum = int(criteria.get("minMinutes") or 0)
    if minutes < minimum:
        missing.append(f"{round((minimum - minutes) / 60)} h de travail encore à fournir")

    if criteria.get("requireCapstone") and not (progress.notes or {}).get("capstoneValidated"):
        missing.append(f"preuve de fin non déposée ({criteria.get('evidenceLabel', '')})")

    return missing


def cloturer_formation(
    session: Session, *, request_id: uuid.UUID, employee_id: str
) -> TrainingRequest:
    """Clôture la formation et réinjecte la fin de parcours dans la collecte."""
    request = demande_du_collaborateur(session, request_id, employee_id)
    if request.status != TrainingRequestStatus.IN_PROGRESS:
        raise InvalidTransition()

    missing = conditions_de_fin(session, request)
    if missing:
        raise MissingUnits(missing)

    program = programme(session, request.id)
    progress = progression(session, request.id)
    contenu = program.content
    minutes = sum(int(item.get("minutesSpent") or 0) for item in (progress.units or []))
    unites_terminees = sum(1 for item in (progress.units or []) if item.get("status") == "DONE")

    request.status = TrainingRequestStatus.COMPLETED
    request.completed_at = _now()
    progress.percent = 100
    progress.completed_at = _now()
    progress.notes = {**(progress.notes or {}), "masterGatePassed": True}

    # Réinjection dans la collecte permanente.
    niveau = round(
        int(contenu["levelFrom"]) + (int(contenu["levelTo"]) - int(contenu["levelFrom"])) * 0.6
    )
    preuve = (progress.notes or {}).get("capstoneProof") or capstone_of(contenu)["deliverable"]
    evenement = CollectionEvent(
        employee_id=employee_id,
        event_id=f"tc-{request.id}",
        source=CollectionSource.TRAINING_COMPLETION,
        event_type=CollectionEventType.TRAINING_DONE,
        occurred_at=_now(),
        label=f"Formation terminée — {program.title}",
        detail=(
            f"{unites_terminees} unité(s) terminée(s), {round(minutes / 60)} h de travail, "
            f"preuve : {preuve.rstrip('. ')}."
        ),
        skill_codes=[contenu["skillCode"]],
        observed=True,
        confidence=0.8,
        proof=preuve,
        payload={
            "requestId": str(request.id),
            "programTitle": program.title,
            "levelFrom": contenu["levelFrom"],
            "levelTo": contenu["levelTo"],
            "minutesSpent": minutes,
            "unitsDone": unites_terminees,
        },
    )
    session.add(evenement)
    _toucher_source(
        session, employee_id, CollectionSource.TRAINING_COMPLETION, "Formation terminée"
    )

    # Le niveau progresse, mais l'écart n'est pas clos : l'évaluation décide.
    gap = session.get(SkillGap, request.gap_id)
    skill = session.get(Skill, gap.skill_id) if gap is not None else None
    if gap is not None and skill is not None:
        estimation = session.scalar(
            select(SkillEstimate).where(
                SkillEstimate.employee_id == employee_id,
                SkillEstimate.skill_id == skill.id,
            )
        )
        if estimation is None:
            # Le collaborateur n'avait aucune estimation : la fin de parcours
            # en pose une, datée, sans effacer ce qui existe déjà.
            estimation = SkillEstimate(
                employee_id=employee_id,
                skill_id=skill.id,
                level=niveau,
                target=gap.target_level,
                confidence=0.8,
                trend=1,
                source=SkillSource.OBSERVED,
                last_assessed_at=_now(),
            )
            session.add(estimation)
        else:
            # Non-régression : une fin de formation ne redescend jamais un
            # niveau déjà atteint, et ne déclass jamais une compétence
            # évaluée ou certifiée en simple observation.
            niveau = max(niveau, estimation.level)
            session.add(
                SkillEstimateHistory(
                    employee_id=employee_id,
                    skill_id=skill.id,
                    previous_level=estimation.level,
                    new_level=niveau,
                    cause=SkillChangeCause.FORMATION,
                    confidence=0.8,
                    evidence_ids=[str(evenement.id)],
                )
            )
            estimation.level = niveau
            if estimation.source not in (SkillSource.ASSESSED, SkillSource.CERTIFIED):
                estimation.source = SkillSource.OBSERVED
                estimation.confidence = 0.8
            estimation.last_assessed_at = _now()
            estimation.trend = 1
        gap.current_level = niveau
        gap.status = GapLifecycle.PARTIELLEMENT_RESOLU
        gap.resolved_at = None
        # La priorité suit le déficit courant : elle est recalculée et datée
        # à chaque progression, au lieu de rester celle de la création.
        analysis.recalculer_priorite(gap)
        session.add(
            Evidence(
                employee_id=employee_id,
                gap_id=gap.id,
                source=CollectionSource.TRAINING_COMPLETION,
                label=f"Formation terminée — {program.title}",
                observed_at=_now(),
                verified=True,
                weight=0.8,
                payload={"requestId": str(request.id), "niveau": niveau},
            )
        )

    notifications.notifier(
        session,
        employee_id=employee_id,
        type=AppNotificationType.TRAINING_COMPLETED,
        title=f"Formation terminée : {contenu['skillLabel']}",
        message=(
            "Votre preuve de fin est enregistrée. Choisissez maintenant votre méthode "
            "d’évaluation parmi les cinq disponibles."
        ),
        audience=["EMPLOYEE", "MANAGER"],
        link=f"/app/evaluations/{request.id}",
    )
    audit.journaliser(
        session,
        actor="Agent de formation",
        action="Fin de formation",
        target=str(request.id),
        detail=(
            f"{program.title} terminé — {unites_terminees} unités, "
            f"{round(minutes / 60)} h, preuve déposée."
        ),
        employee_id=employee_id,
    )
    session.commit()
    session.refresh(request)
    return request
