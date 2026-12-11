"""Jeu de données de démonstration, aligné sur la démonstration frontend.

Le seed est idempotent : le relancer ne duplique rien. Il crée les quatre
comptes de démonstration, le profil du collaborateur, les six compétences
suivies, leurs écarts, les preuves associées et une photo des 13 KPI.
"""

import argparse
import calendar
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from argon2 import PasswordHasher
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.db import SessionLocal
from app.core.tenant import (
    SLUG_ORGANISATION_DEFAUT,
    portee_plateforme,
    poser_organization,
)
from app.models import (
    AuditEntry,
    Certificate,
    CollectionEvent,
    CollectionRun,
    Consent,
    ConsentEvent,
    DataSource,
    Device,
    EmployeeProfile,
    Evaluation,
    EvaluationRecord,
    Evidence,
    KpiSnapshot,
    Notification,
    Organization,
    Program,
    RefreshToken,
    Skill,
    SkillEstimate,
    SkillEstimateHistory,
    SkillGap,
    TrainingProgress,
    TrainingRequest,
    User,
)
from app.models.enums import (
    AppNotificationType,
    CollectionEventType,
    CollectionRunKind,
    CollectionRunStatus,
    CollectionSource,
    DataSourceStatus,
    Domain,
    EvaluationMethod,
    EvaluationStatus,
    GapLifecycle,
    GapPriority,
    Role,
    RoleSource,
    SkillChangeCause,
    SkillSource,
    TrainingFormat,
    TrainingRequestStatus,
)

NAMESPACE = uuid.UUID("2f1f0a9c-5b1e-4a5e-9d2f-6f0b2c8d4e11")

EMPLOYEE_ID = "emp-0001"

# Historique de niveau sur six mois, du plus ancien au plus récent :
# `MOIS_HISTORIQUE` donne le nombre de mois de recul, `PAS_HISTORIQUE` le
# niveau en deçà du niveau actuel (l'index + 1 donne le pas du mois suivant).
# Ces progressions sont **horodatées** : les tendances RH et la réduction des
# écarts se calculent sur des dates réelles.
MOIS_HISTORIQUE = (5, 4, 3, 2, 1, 0)
PAS_HISTORIQUE = (9, 8, 7, 5, 2, 1, 0)

# Exécutions de collecte quotidiennes du jeu de démonstration : la couverture
# de collecte est mesurée, jamais recopiée.
JOURS_DE_COLLECTE = 30

# Outils observés sur le poste, avec la compétence associée.
OUTILS_DEMO = (
    ("Docker Desktop", "docker"),
    ("Visual Studio Code", "python"),
    ("Git", "git"),
    ("Navigateur", "docker"),
    ("Terminal", "linux"),
    ("Excel", "sql"),
)


@dataclass(frozen=True)
class DemoAccount:
    email: str
    role: Role
    employee_id: str | None
    full_name: str
    department: str
    job_title: str


@dataclass(frozen=True)
class DemoSkill:
    code: str
    label: str
    category: str
    level: int
    target: int
    confidence: float
    trend: int
    source: SkillSource
    formats: list[str] = field(default_factory=list)
    inference: str = ""


DEMO_ACCOUNTS = (
    DemoAccount(
        email="soufiane.mechta@workadapt.demo",
        role=Role.EMPLOYEE,
        employee_id=EMPLOYEE_ID,
        full_name="Soufiane Mechta",
        department="Ingénierie",
        job_title="Développeur serveur",
    ),
    DemoAccount(
        email="ahmed.elfellah@workadapt.demo",
        role=Role.MANAGER,
        employee_id=None,
        full_name="Ahmed El Fellah",
        department="Ingénierie",
        job_title="Responsable ingénierie",
    ),
    DemoAccount(
        email="kawtar.souiyah@workadapt.demo",
        role=Role.RH,
        employee_id=None,
        full_name="Kawtar Souiyah",
        department="Développement RH",
        job_title="Responsable développement RH",
    ),
    DemoAccount(
        email="yassine.berrada@workadapt.demo",
        role=Role.ADMIN,
        employee_id=None,
        full_name="Yassine Berrada",
        department="Plateforme",
        job_title="Administrateur plateforme",
    ),
)

SKILLS = (
    DemoSkill(
        code="docker",
        label="Docker",
        category="Infrastructure",
        level=45,
        target=80,
        confidence=0.72,
        trend=3,
        source=SkillSource.OBSERVED,
        formats=["PRACTICAL", "PROJECT", "SIMULATION", "MULTIMEDIA"],
        inference=(
            "Usage régulier de Docker sans optimisation d'image ni automatisation : "
            "les gestes de base sont acquis, la fiabilité industrielle ne l'est pas."
        ),
    ),
    DemoSkill(
        code="cicd",
        label="CI/CD",
        category="Industrialisation",
        level=25,
        target=70,
        confidence=0.66,
        trend=1,
        source=SkillSource.OBSERVED,
        formats=["PRACTICAL", "PROJECT", "MULTIMEDIA"],
        inference=(
            "Les chaînes d'intégration échouent et aucune session d'intégration "
            "continue n'est observée : la pratique reste très limitée."
        ),
    ),
    DemoSkill(
        code="kubernetes",
        label="Kubernetes",
        category="Infrastructure",
        level=30,
        target=65,
        confidence=0.58,
        trend=0,
        source=SkillSource.DECLARED,
        formats=["PRACTICAL", "SIMULATION"],
        inference=(
            "La compétence est déclarée dans le CV sans projet ni manipulation "
            "observée : elle ne peut pas être considérée comme maîtrisée."
        ),
    ),
    DemoSkill(
        code="tests",
        label="Tests automatisés",
        category="Qualité",
        level=55,
        target=75,
        confidence=0.81,
        trend=2,
        source=SkillSource.OBSERVED,
        formats=["INTERACTIVE", "PRACTICAL"],
        inference=(
            "Commits réguliers contenant des tests unitaires et couverture "
            "consultée : la pratique est réelle mais reste incomplète."
        ),
    ),
    DemoSkill(
        code="angular",
        label="Angular",
        category="Interfaces",
        level=40,
        target=70,
        confidence=0.69,
        trend=-1,
        source=SkillSource.OBSERVED,
        formats=["PROJECT", "MULTIMEDIA"],
        inference=(
            "Déclarée forte en CV et observée sur l'éditeur, mais aucun projet "
            "récent n'est attesté : la maîtrise opérationnelle n'est pas démontrée."
        ),
    ),
    DemoSkill(
        code="git",
        label="Git",
        category="Collaboration",
        level=70,
        target=75,
        confidence=0.88,
        trend=1,
        source=SkillSource.OBSERVED,
        formats=["COLLABORATIVE", "INTERACTIVE"],
        inference=(
            "Commits, demandes de fusion et revues régulières : la pratique "
            "quotidienne est établie, l'écart résiduel est marginal."
        ),
    ),
)

DATA_SOURCES = (
    ("COLLECTOR", "Collecteur local", "Activité de bureau observée", DataSourceStatus.CONNECTED),
    (
        "CONNECTED_APP",
        "Applications connectées",
        "Projets et dépôts consultés",
        DataSourceStatus.CONNECTED,
    ),
    ("CV", "CV", "Expériences déclarées", DataSourceStatus.PARTIAL),
    ("INTERVIEW", "Entretien assisté", "Questions de cadrage", DataSourceStatus.NOT_CONNECTED),
)

# Les 13 KPI du CDC : les codes, libellés, cibles et unités sont définis une
# seule fois, dans `app.services.pilotage`. Le seed ne fournit que les
# **données** à partir desquelles ils sont calculés — jamais des valeurs.


def stable_uuid(key: str) -> uuid.UUID:
    return uuid.uuid5(NAMESPACE, key)


def _il_y_a_mois(reference: datetime, mois: int) -> datetime:
    """Date située `mois` mois calendaires avant `reference`.

    Le jour est ramené au dernier jour du mois visé quand le mois d'origine
    n'existe pas dans le mois cible (31 janvier → 28 ou 29 février).
    """
    total = reference.month - 1 - mois
    annee = reference.year + total // 12
    numero = total % 12 + 1
    jour = min(reference.day, calendar.monthrange(annee, numero)[1])
    return reference.replace(year=annee, month=numero, day=jour)


def priority_for(gap: int) -> GapPriority:
    if gap >= 30:
        return GapPriority.HIGH
    if gap >= 15:
        return GapPriority.MEDIUM
    return GapPriority.LOW


def _curriculum(
    request_id: str,
    format: TrainingFormat,
    skill: Skill,
    level_from: int,
    level_to: int,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Construit un curriculum réel avec le constructeur du serveur.

    Le jeu de démonstration n'invente pas un parcours : il utilise le même
    constructeur que les demandes de formation, pour que la lecture du
    curriculum soit exactement la même des deux côtés.
    """
    from app.services.knowledge import knowledge_for
    from app.services.training_content import (
        BuildContext,
        build_program,
        program_units,
    )

    contexte = BuildContext(
        request_id=request_id,
        format=format,
        skill_code=skill.code,
        skill_label=skill.label,
        subject=f"{skill.label} appliqué au poste",
        domain=Domain.DEV,
        level_from=level_from,
        level_to=level_to,
        weekly_hours=6,
    )
    pack = knowledge_for(skill.code, skill.label, contexte.subject, contexte.domain)
    programme = build_program(contexte, pack)
    return programme, program_units(programme)


def _demande_en_attente(
    session: Session,
    now: datetime,
    gap: SkillGap,
    skill: Skill,
) -> None:
    """Demande soumise au superviseur : la validation reste à faire.

    Elle donne au superviseur une validation à rendre, et au collaborateur un
    parcours déjà lisible avant toute décision.
    """
    demande = TrainingRequest(
        id=stable_uuid("request:pending:cicd"),
        employee_id=EMPLOYEE_ID,
        gap_id=gap.id,
        format=TrainingFormat.PRACTICAL,
        status=TrainingRequestStatus.PENDING,
        justification=(
            "Combler l'écart d'intégration et de livraison continues : passer "
            "d'une chaîne fragile à un déploiement maîtrisé et vérifiable."
        ),
        estimated_hours=15.0,
        requested_at=gap.detected_at,
    )
    session.add(demande)
    session.flush()

    programme, unites = _curriculum(
        str(demande.id), TrainingFormat.PRACTICAL, skill, gap.current_level, gap.target_level
    )
    session.add(
        Program(
            request_id=demande.id,
            format=TrainingFormat.PRACTICAL,
            title=programme["title"],
            content=programme,
            pass_score=int(programme["completion"]["passScore"]),
            duration_minutes=sum(unite["minutes"] for unite in unites),
            completion=programme["completion"],
            version=1,
            created_at=gap.detected_at + timedelta(minutes=4),
            updated_at=gap.detected_at + timedelta(minutes=4),
        )
    )
    session.add(
        TrainingProgress(
            request_id=demande.id,
            employee_id=EMPLOYEE_ID,
            percent=0,
            current_unit_id=None,
            units=[
                {"unitId": unite["id"], "status": "LOCKED", "minutesSpent": 0} for unite in unites
            ],
            notes={"capstoneSubmitted": False, "capstoneValidated": False},
        )
    )
    gap.status = GapLifecycle.RECONNU


def _parcours_archives(
    session: Session,
    now: datetime,
    users: dict[str, User],
    gap: SkillGap,
    skill: Skill,
) -> None:
    """Boucle terminée et certifiée : le jeu de démonstration montre un parcours abouti.

    La demande est close, l'épreuve est corrigée, le certificat est délivré :
    les KPI de flux, d'évaluation et de certification ont donc un terrain réel
    à mesurer.
    """
    from app.services.evaluation import recommendations
    from app.services.evaluation_content import build_evaluation_document

    demande = TrainingRequest(
        id=stable_uuid("request:archive:git"),
        employee_id=EMPLOYEE_ID,
        gap_id=gap.id,
        format=TrainingFormat.INTERACTIVE,
        status=TrainingRequestStatus.COMPLETED,
        justification="Remise à niveau Git lors de la campagne précédente.",
        estimated_hours=11.0,
        supervisor_id=users["MANAGER"].id,
        supervisor_note="Curriculum validé après revue complète.",
        requested_at=gap.detected_at,
        decided_at=gap.detected_at + timedelta(days=1),
        started_at=gap.detected_at + timedelta(days=2),
        completed_at=now - timedelta(days=20),
    )
    session.add(demande)
    session.flush()

    programme, unites = _curriculum(str(demande.id), TrainingFormat.INTERACTIVE, skill, 62, 70)
    session.add(
        Program(
            request_id=demande.id,
            format=TrainingFormat.INTERACTIVE,
            title=programme["title"],
            content=programme,
            pass_score=int(programme["completion"]["passScore"]),
            duration_minutes=sum(unite["minutes"] for unite in unites),
            completion=programme["completion"],
            version=1,
            created_at=gap.detected_at + timedelta(minutes=4),
            updated_at=gap.detected_at + timedelta(minutes=4),
        )
    )
    session.add(
        TrainingProgress(
            request_id=demande.id,
            employee_id=EMPLOYEE_ID,
            percent=100,
            current_unit_id=None,
            units=[
                {
                    "unitId": unite["id"],
                    "status": "DONE",
                    "minutesSpent": unite["minutes"],
                }
                for unite in unites
            ],
            notes={"capstoneSubmitted": True, "capstoneValidated": True},
            completed_at=now - timedelta(days=20),
        )
    )

    document = build_evaluation_document(programme, EvaluationMethod.KNOWLEDGE_TEST)
    epreuve = Evaluation(
        id=stable_uuid("evaluation:archive:git"),
        request_id=demande.id,
        employee_id=EMPLOYEE_ID,
        method=EvaluationMethod.KNOWLEDGE_TEST,
        status=EvaluationStatus.CORRIGEE,
        document=document,
        answers={},
        duration_minutes=60,
        opened_at=now - timedelta(days=21),
        submitted_at=now - timedelta(days=20),
    )
    session.add(epreuve)
    session.flush()

    criteres = [
        "Test de connaissances ≥ 75",
        "Toutes les unités terminées",
        "Livrable final validé",
    ]
    rapport = {
        "decision": "REUSSI",
        "levelBefore": 62,
        "levelAfter": 70,
        "criteria": [{"label": critere, "earned": 84, "max": 100} for critere in criteres],
        "recommendations": recommendations(programme, "REUSSI", []),
        "weaknesses": [],
        "summary": "Maîtrise démontrée sur le périmètre du parcours.",
    }
    session.add(
        EvaluationRecord(
            id=stable_uuid("evaluation-record:archive:git"),
            evaluation_id=epreuve.id,
            request_id=demande.id,
            employee_id=EMPLOYEE_ID,
            score=84.0,
            passed=True,
            blocking_failures=[],
            criterion_results=[],
            report=rapport,
            corrected_at=now - timedelta(days=20),
        )
    )

    certificat = Certificate(
        id=stable_uuid("certificate:archive:git"),
        employee_id=EMPLOYEE_ID,
        request_id=demande.id,
        evaluation_id=epreuve.id,
        formation_title=programme["title"],
        skill_label=skill.label,
        method=EvaluationMethod.KNOWLEDGE_TEST,
        format=TrainingFormat.INTERACTIVE,
        score=84.0,
        level_before=62,
        level_after=70,
        criteria=criteres,
        serial="WA-2025-000241",
        issued_at=now - timedelta(days=20),
    )
    session.add(certificat)
    session.flush()

    demande.evaluation_id = epreuve.id
    demande.certificate_id = certificat.id

    # La certification est la cause du dernier gain de niveau : elle est
    # tracée dans l'historique des compétences.
    session.add(
        SkillEstimateHistory(
            id=stable_uuid("history:archive:git"),
            employee_id=EMPLOYEE_ID,
            skill_id=skill.id,
            previous_level=68,
            new_level=70,
            cause=SkillChangeCause.EVALUATION,
            confidence=0.9,
            evidence_ids=[],
            at=now - timedelta(days=20),
        )
    )

    gap.current_level = 70
    gap.status = GapLifecycle.PARTIELLEMENT_RESOLU
    gap.resolved_at = None


def organisation_installation(session: Session) -> Organization:
    """Organisation de l'installation, créée si elle n'existe pas encore.

    Le produit est mono-entreprise : une installation porte une seule
    organisation. Cette fonction la crée au premier démarrage et la
    retrouve ensuite.
    """
    organisation = session.scalar(
        select(Organization).where(Organization.slug == SLUG_ORGANISATION_DEFAUT)
    )
    if organisation is None:
        organisation = Organization(
            slug=SLUG_ORGANISATION_DEFAUT,
            name="WorkAdapt AI",
        )
        session.add(organisation)
        session.flush()
    return organisation


def seed(session: Session, password: str) -> None:
    """Crée le jeu de démonstration s'il n'existe pas déjà."""
    # L'organisation est établie **avant** toute lecture : c'est elle qui
    # donne le périmètre de toutes les données créées ensuite.
    organisation = organisation_installation(session)
    session.commit()
    poser_organization(organisation.id)

    existing = session.scalar(select(User.id).limit(1))
    if existing is not None:
        return

    hasher = PasswordHasher()
    password_hash = hasher.hash(password)
    now = datetime.now(UTC)

    users: dict[str, User] = {}
    skills: dict[str, Skill] = {}
    gaps: dict[str, SkillGap] = {}
    for account in DEMO_ACCOUNTS:
        user = User(
            id=stable_uuid(f"user:{account.email}"),
            email=account.email,
            password_hash=password_hash,
            role=account.role,
            role_source=RoleSource.DEMO,
            role_validated_at=now,
            employee_id=account.employee_id,
            full_name=account.full_name,
            department=account.department,
            job_title=account.job_title,
            is_active=True,
        )
        session.add(user)
        users[account.role.value] = user

    session.flush()

    # Encadrant direct du collaborateur de démonstration : c'est lui qui
    # valide ses parcours. Un collaborateur sans encadrant affecté n'est
    # visible d'aucun encadrant — le cloisonnement est appliqué par le
    # serveur, jamais déduit du rôle.
    users[Role.EMPLOYEE.value].manager_id = users[Role.MANAGER.value].id

    employee = users[Role.EMPLOYEE.value]
    session.add(
        EmployeeProfile(
            id=stable_uuid("profile:emp-0001"),
            user_id=employee.id,
            employee_id=EMPLOYEE_ID,
            first_name="Soufiane",
            last_name="Mechta",
            email=employee.email,
            department="Ingénierie",
            job_title="Développeur serveur",
            domain=Domain.DEV,
            tools=["Docker", "Git", "IntelliJ", "PostgreSQL"],
            goals="Renforcer la maîtrise de l'industrialisation et des interfaces.",
            cv={
                "fileName": "cv-soufiane-mechta.pdf",
                "experiences": ["Développeur serveur — 2 ans"],
                "skills": ["Java", "Python", "Docker"],
                "tools": ["Docker", "Git", "IntelliJ"],
                "certifications": [],
                "projects": ["API de facturation"],
            },
            past_trainings=[
                {
                    "id": "past-1",
                    "title": "Fondamentaux Docker",
                    "provider": "Formation interne",
                    "year": 2025,
                    "completed": True,
                }
            ],
            preferences={"language": "fr", "reminders": True},
            onboarding_completed_at=now,
        )
    )
    session.add(
        Consent(
            id=stable_uuid("consent:emp-0001"),
            employee_id=EMPLOYEE_ID,
            collect=True,
            share_with_supervisor=True,
        )
    )
    session.add(
        ConsentEvent(
            id=stable_uuid("consent-event:emp-0001"),
            employee_id=EMPLOYEE_ID,
            collect=True,
            share_with_supervisor=True,
            reason="Jeu de démonstration",
            changed_at=now,
        )
    )

    for source in DATA_SOURCES:
        session.add(
            DataSource(
                id=stable_uuid(f"source:{EMPLOYEE_ID}:{source[0]}"),
                employee_id=EMPLOYEE_ID,
                code=CollectionSource(source[0]),
                label=source[1],
                description=source[2],
                status=source[3],
                last_sync=now,
                records=12,
            )
        )

    # --- Collecte permanente : un mois d'exécutions quotidiennes ------------
    #
    # Les exécutions sont réelles (statut, nombre de relevés, sources) : la
    # couverture de collecte est mesurée sur ces lignes, pas recopiée d'une
    # valeur de démonstration. Une exécution a échoué : la couverture reste
    # sous la cible, comme dans la réalité.
    for jour in range(JOURS_DE_COLLECTE):
        debut = now - timedelta(days=jour + 2)
        echec = jour == 7
        execution = CollectionRun(
            id=stable_uuid(f"run:{EMPLOYEE_ID}:{jour}"),
            employee_id=EMPLOYEE_ID,
            kind=CollectionRunKind.DAILY,
            status=CollectionRunStatus.FAILED if echec else CollectionRunStatus.SUCCESS,
            started_at=debut.replace(hour=8, minute=12, second=0, microsecond=0),
            finished_at=debut.replace(hour=8, minute=14, second=0, microsecond=0),
            events_count=0,
            new_gaps=0,
            sources_used=["COLLECTOR"],
            error=(
                "Collecteur interrompu : poste hors ligne pendant la fenêtre de synchronisation."
                if echec
                else None
            ),
        )
        session.add(execution)
        session.flush()

        if echec:
            continue

        outil, competence = OUTILS_DEMO[jour % len(OUTILS_DEMO)]
        session.add(
            CollectionEvent(
                id=stable_uuid(f"event:{EMPLOYEE_ID}:{jour}"),
                employee_id=EMPLOYEE_ID,
                run_id=execution.id,
                event_id=f"seed-obs-{jour}",
                source=CollectionSource.COLLECTOR,
                event_type=CollectionEventType.APP_USAGE,
                occurred_at=debut.replace(hour=9, minute=30, second=0, microsecond=0),
                label=f"Session de travail observée sur {outil}",
                detail=(
                    "Activité relevée sur le poste : la présence seule ne démontre "
                    "aucune maîtrise, une évaluation reste nécessaire."
                ),
                skill_codes=[competence],
                observed=True,
                confidence=0.55,
                proof=f"Collecteur local · {outil}",
                payload={
                    "app": {"tool": outil, "name": outil},
                    "duration_seconds": 1800 + (jour % 5) * 600,
                },
            )
        )
        execution.events_count = 1

    for entry in SKILLS:
        skill = Skill(
            id=stable_uuid(f"skill:{entry.code}"),
            code=entry.code,
            label=entry.label,
            category=entry.category,
            description=None,
        )
        session.add(skill)
        session.flush()
        skills[entry.code] = skill

        session.add(
            SkillEstimate(
                id=stable_uuid(f"estimate:{EMPLOYEE_ID}:{entry.code}"),
                employee_id=EMPLOYEE_ID,
                skill_id=skill.id,
                level=entry.level,
                target=entry.target,
                confidence=entry.confidence,
                trend=entry.trend,
                source=entry.source,
                last_assessed_at=now - timedelta(days=1),
            )
        )

        # Six mois d'historique de niveau : les tendances RH et la réduction
        # des écarts se calculent sur des dates réelles, pas sur des valeurs
        # inventées à l'affichage. Les trois derniers mois sont attribués à
        # des formations : le gain par formation est donc mesurable.
        # Pour Git, la progression récente vient de la certification
        # archivée : elle est tracée plus bas, avec sa cause réelle.
        for index, mois in enumerate(MOIS_HISTORIQUE):
            if entry.code == "git" and index >= 4:
                continue
            previous = max(0, entry.level - PAS_HISTORIQUE[index])
            nouveau = max(0, entry.level - PAS_HISTORIQUE[index + 1])
            session.add(
                SkillEstimateHistory(
                    id=stable_uuid(f"history:{EMPLOYEE_ID}:{entry.code}:{mois}"),
                    employee_id=EMPLOYEE_ID,
                    skill_id=skill.id,
                    previous_level=previous,
                    new_level=nouveau,
                    cause=(
                        SkillChangeCause.FORMATION
                        if index >= len(MOIS_HISTORIQUE) - 3
                        else SkillChangeCause.ACTIVITE_OBSERVEE
                    ),
                    confidence=entry.confidence,
                    evidence_ids=[],
                    at=_il_y_a_mois(now, mois),
                )
            )

        # L'écart Git a été repris il y a un mois : c'est la campagne
        # précédente, dont la boucle est archivée plus bas.
        detecte = now - timedelta(days=32) if entry.code == "git" else now - timedelta(days=1)
        gap = SkillGap(
            id=stable_uuid(f"gap:{EMPLOYEE_ID}:{entry.code}"),
            employee_id=EMPLOYEE_ID,
            skill_id=skill.id,
            current_level=entry.level,
            target_level=entry.target,
            priority=priority_for(entry.target - entry.level),
            confidence=entry.confidence,
            inference=entry.inference,
            sources=["OBSERVED", "DECLARED"],
            recommended_formats=entry.formats,
            status=GapLifecycle.NOUVEAU,
            detected_at=detecte,
        )
        session.add(gap)
        session.flush()
        gaps[entry.code] = gap

        session.add(
            Evidence(
                id=stable_uuid(f"evidence:{EMPLOYEE_ID}:{entry.code}"),
                employee_id=EMPLOYEE_ID,
                gap_id=gap.id,
                source=CollectionSource.CONNECTED_APP,
                label=f"Activité observée sur {entry.label}",
                observed_at=now - timedelta(days=2),
                verified=True,
                weight=entry.confidence,
                payload={"skill": entry.code},
            )
        )

        # Notifications de démonstration : la boucle doit rester lisible.
        # La notification du collaborateur lui est personnelle ; celle du
        # superviseur est adressée au rôle, jamais à une personne.
        session.add(
            Notification(
                id=stable_uuid(f"notification:gap:{entry.code}"),
                employee_id=EMPLOYEE_ID,
                type=AppNotificationType.GAP_DETECTED,
                title=f"Écart détecté : {entry.label}",
                message=(
                    f"Niveau {entry.level} sur 100, cible {entry.target}. "
                    "La maîtrise n'est pas déduite de la seule présence : "
                    "une évaluation reste nécessaire."
                ),
                link="/app/competences",
                audience=["EMPLOYEE"],
                read_at=None,
                created_at=now - timedelta(days=1),
            )
        )
        session.add(
            Notification(
                id=stable_uuid(f"notification:queue:{entry.code}"),
                employee_id=None,
                type=AppNotificationType.GAP_QUEUED,
                title=f"Parcours à proposer : {entry.label}",
                message=(
                    f"Écart de {entry.target - entry.level} points, priorité "
                    f"{priority_for(entry.target - entry.level).value.lower()}. "
                    "Un parcours peut être proposé et soumis à validation."
                ),
                link="/app/validations",
                audience=["MANAGER"],
                read_at=None,
                created_at=now - timedelta(days=1),
            )
        )

    # Notification d'encadrement RH : elle est **agrégée**, aucun collaborateur
    # n'y figure.
    session.add(
        Notification(
            id=stable_uuid("notification:rh:ecarts"),
            employee_id=None,
            type=AppNotificationType.GAP_QUEUED,
            title="Écarts à traiter",
            message=(
                f"{len(SKILLS)} compétences sont suivies et autant d'écarts "
                "awaitent une proposition de parcours. Vue agrégée : aucun "
                "collaborateur n'y figure."
            ),
            link="/app/rh/besoins",
            audience=["RH", "ADMIN"],
            read_at=None,
            created_at=now - timedelta(days=1),
        )
    )

    # --- Boucles de formation déjà engagées --------------------------------
    #
    # Une boucle archivée et certifiée (campagne précédente) et une demande
    # en attente de validation : le tableau de bord RH a donc un terrain réel
    # à mesurer, et le superviseur a une validation à rendre.
    if "git" in gaps:
        _parcours_archives(session, now, users, gaps["git"], skills["git"])
    if "cicd" in gaps:
        _demande_en_attente(session, now, gaps["cicd"], skills["cicd"])

    session.add(
        AuditEntry(
            id=stable_uuid("audit:demo"),
            actor="Administrateur plateforme",
            action="Initialisation de la démonstration",
            target="base de données",
            detail="Jeu de données de démonstration créé",
            ip=None,
            employee_id=None,
            at=now,
        )
    )

    session.commit()

    # La photo des KPI est **calculée** sur le jeu de données qui vient d'être
    # écrit : elle ne recopie aucune valeur de démonstration. Les cibles et les
    # libellés restent ceux du CDC, définis dans `app.services.pilotage`.
    from app.services.pilotage import calculer_kpis

    session.add(
        KpiSnapshot(
            id=stable_uuid("kpi:demo"),
            captured_at=datetime.now(UTC),
            payload=[kpi.vue() for kpi in calculer_kpis(session)],
        )
    )
    session.commit()


def reset(session: Session) -> None:
    """Supprime le jeu de démonstration (comptes et données rattachées).

    La purge traverse les organisations : elle vide l'installation
    entière, pas seulement l'organisation courante.
    """
    with portee_plateforme():
        session.execute(delete(AuditEntry))
        session.execute(delete(KpiSnapshot))
        session.execute(delete(Notification))
        session.execute(delete(Evidence))
        session.execute(delete(SkillGap))
        session.execute(delete(SkillEstimateHistory))
        session.execute(delete(SkillEstimate))
        session.execute(delete(Skill))
        session.execute(delete(DataSource))
        session.execute(delete(ConsentEvent))
        session.execute(delete(Consent))
        session.execute(delete(EmployeeProfile))
        session.execute(delete(CollectionEvent))
        session.execute(delete(CollectionRun))
        session.execute(delete(Device))
        session.execute(delete(RefreshToken))
        session.execute(delete(User))
    session.commit()


def main() -> None:
    parser = argparse.ArgumentParser(description="Jeu de données de démonstration")
    parser.add_argument(
        "--force",
        action="store_true",
        help="réinitialise les données de démonstration avant de les recréer",
    )
    parser.add_argument(
        "--password",
        default=settings.seed_password,
        help="mot de passe des comptes de démonstration",
    )
    args = parser.parse_args()

    with SessionLocal() as session:
        if args.force:
            reset(session)
        seed(session, args.password)

    print("Jeu de démonstration créé (mot de passe : voir --password ou SEED_PASSWORD).")


if __name__ == "__main__":
    main()
