"""Jeu de données de démonstration, aligné sur la démonstration frontend.

Le seed est idempotent : le relancer ne duplique rien. Il crée les quatre
comptes de démonstration, le profil du collaborateur, les six compétences
suivies, leurs écarts, les preuves associées et une photo des 13 KPI.
"""

import argparse
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from argon2 import PasswordHasher
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.db import SessionLocal
from app.models import (
    AuditEntry,
    CollectionEvent,
    CollectionRun,
    Consent,
    ConsentEvent,
    DataSource,
    Device,
    EmployeeProfile,
    Evidence,
    KpiSnapshot,
    RefreshToken,
    Skill,
    SkillEstimate,
    SkillGap,
    User,
)
from app.models.enums import (
    CollectionSource,
    DataSourceStatus,
    Domain,
    GapLifecycle,
    GapPriority,
    Role,
    RoleSource,
    SkillSource,
)

NAMESPACE = uuid.UUID("2f1f0a9c-5b1e-4a5e-9d2f-6f0b2c8d4e11")

EMPLOYEE_ID = "emp-0001"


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

KPIS = (
    ("COLLECT_COVERAGE", "Couverture de collecte", 95, 96, "PERCENT", "UP"),
    ("SKILL_PRECISION", "Précision d'identification des compétences", 80, 82, "PERCENT", "UP"),
    ("GAP_RELEVANCE", "Pertinence des écarts", 80, 84, "PERCENT", "UP"),
    ("RECO_RELEVANCE", "Pertinence des recommandations", 80, 81, "PERCENT", "UP"),
    ("GENERATION_TIME", "Temps de génération d'un parcours", 10, 4, "MINUTES", "DOWN"),
    ("APPROVAL_RATE", "Taux d'approbation", 70, 78, "PERCENT", "UP"),
    ("COMPLETION_RATE", "Taux de complétion", 70, 64, "PERCENT", "UP"),
    ("EVAL_SUCCESS", "Taux de réussite aux évaluations", 75, 71, "PERCENT", "UP"),
    ("SKILL_GAIN", "Amélioration des compétences", 15, 17, "POINTS", "UP"),
    ("GAP_REDUCTION", "Réduction des écarts", 30, 34, "PERCENT", "UP"),
    ("LOOP_COMPLETION", "Taux de boucles terminées", 60, 58, "PERCENT", "UP"),
    ("WORKFLOW_SUCCESS", "Taux de réussite des flux de travail", 90, 92, "PERCENT", "UP"),
    ("API_LATENCY", "Temps de réponse API", 2, 1.4, "SECONDS", "DOWN"),
)


def stable_uuid(key: str) -> uuid.UUID:
    return uuid.uuid5(NAMESPACE, key)


def priority_for(gap: int) -> GapPriority:
    if gap >= 30:
        return GapPriority.HIGH
    if gap >= 15:
        return GapPriority.MEDIUM
    return GapPriority.LOW


def seed(session: Session, password: str) -> None:
    """Crée le jeu de démonstration s'il n'existe pas déjà."""
    existing = session.scalar(select(User.id).limit(1))
    if existing is not None:
        return

    hasher = PasswordHasher()
    password_hash = hasher.hash(password)
    now = datetime.now(UTC)

    users: dict[str, User] = {}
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
            detected_at=now - timedelta(days=1),
        )
        session.add(gap)
        session.flush()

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

    session.add(
        KpiSnapshot(
            id=stable_uuid("kpi:demo"),
            captured_at=now,
            payload=[
                {
                    "code": code,
                    "label": label,
                    "target": target,
                    "current": current,
                    "unit": unit,
                    "direction": direction,
                }
                for code, label, target, current, unit, direction in KPIS
            ],
        )
    )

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


def reset(session: Session) -> None:
    """Supprime le jeu de démonstration (comptes et données rattachées)."""
    session.execute(delete(AuditEntry))
    session.execute(delete(KpiSnapshot))
    session.execute(delete(Evidence))
    session.execute(delete(SkillGap))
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
