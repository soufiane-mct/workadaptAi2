"""Prépare un compte **synthétique** pour la preuve de bout en bout du tuteur.

Ce script ne modifie **aucun** enregistrement existant : il ajoute un
compte, un profil, un consentement, une estimation et un écart dans
l'organisation de test `preuve-t7`. Il est donc rejouable, et sans impact
sur les données de l'entreprise réelle.

Il n'est pas un script de production : c'est un **outil de preuve**, au même
titre que les autres scripts de `scripts/`.
"""

from __future__ import annotations

import sys
import uuid
from datetime import UTC, datetime
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))

from sqlalchemy import select  # noqa: E402

from app.core.db import SessionLocal  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.core.tenant import contexte_organization  # noqa: E402
from app.models import (  # noqa: E402
    Consent,
    EmployeeProfile,
    Organization,
    Skill,
    SkillEstimate,
    SkillGap,
    User,
)
from app.models.enums import (  # noqa: E402
    Domain,
    GapBasis,
    GapLifecycle,
    GapPriority,
    InferenceOrigin,
    Role,
    RoleSource,
    SkillSource,
)

#: Slug de l'organisation **synthétique** qui porte la preuve.
SLUG = "preuve-t7"

#: Identifiant du collaborateur de la preuve.
EMPLOYEE = "emp-t7-tuteur"

#: Adresse du compte de la preuve.
EMAIL = "tuteur.e2e@exemple.invalid"

#: Adresse du compte **encadrant** de la preuve : c'est lui qui approuve
#: la demande de formation avant que le parcours puisse demarrer.
EMAIL_ENCADRANT = "encadrant.e2e@exemple.invalid"

#: Mot de passe du compte de la preuve — **synthétique**, sans valeur
#: reelle, propre a la base de developpement.
MOT_DE_PASSE = "TuteurE2E!2026"

#: Competence visee par l'ecart.
CODE = "docker"


def _uuid_stable(nom: str) -> uuid.UUID:
    """Identifiant stable : le script est rejouable sans dupliquer."""
    return uuid.uuid5(uuid.NAMESPACE_URL, f"workadapt:tuteur-e2e:{nom}")


def preparer() -> None:
    session = SessionLocal()
    try:
        organisation = session.scalar(select(Organization).where(Organization.slug == SLUG))
        if organisation is None:
            raise SystemExit(f"Organisation de test absente : « {SLUG} ».")
        with contexte_organization(organisation.id):
            compte = session.scalar(select(User).where(User.email == EMAIL))
            if compte is None:
                compte = User(
                    id=_uuid_stable("user"),
                    email=EMAIL,
                    password_hash=hash_password(MOT_DE_PASSE),
                    role=Role.EMPLOYEE,
                    role_source=RoleSource.ADMIN,
                    role_validated_at=datetime.now(UTC),
                    employee_id=EMPLOYEE,
                    full_name="Tuteur Preuve",
                    department="Exploitation",
                    job_title="Automaticien",
                    is_active=True,
                )
                session.add(compte)
                session.flush()
            else:
                compte.password_hash = hash_password(MOT_DE_PASSE)
                compte.role = Role.EMPLOYEE
                compte.role_source = RoleSource.ADMIN
                compte.role_validated_at = datetime.now(UTC)
                compte.is_active = True

            profil = session.scalar(
                select(EmployeeProfile).where(EmployeeProfile.employee_id == EMPLOYEE)
            )
            if profil is None:
                session.add(
                    EmployeeProfile(
                        id=_uuid_stable("profil"),
                        user_id=compte.id,
                        employee_id=EMPLOYEE,
                        first_name="Tuteur",
                        last_name="Preuve",
                        email=EMAIL,
                        department="Exploitation",
                        job_title="Automaticien",
                        domain=Domain.DEV,
                        tools=["Docker"],
                        goals="Comprendre le mecanisme d'invalidation du cache.",
                        past_trainings=[],
                        preferences={"language": "fr"},
                    )
                )

            # L'encadrant de la preuve : c'est lui qui approuve la demande
            # de formation, et c'est lui qui rend la demande visible dans
            # son espace.
            encadrant = session.scalar(
                select(User).where(User.email == EMAIL_ENCADRANT)
            )
            if encadrant is None:
                encadrant = User(
                    id=_uuid_stable("encadrant"),
                    email=EMAIL_ENCADRANT,
                    password_hash=hash_password(MOT_DE_PASSE),
                    role=Role.MANAGER,
                    role_source=RoleSource.ADMIN,
                    role_validated_at=datetime.now(UTC),
                    employee_id=None,
                    full_name="Encadrant Preuve",
                    department="Exploitation",
                    job_title="Responsable d exploitation",
                    is_active=True,
                )
                session.add(encadrant)
                session.flush()
            else:
                encadrant.password_hash = hash_password(MOT_DE_PASSE)
                encadrant.role = Role.MANAGER
                encadrant.role_source = RoleSource.ADMIN
                encadrant.role_validated_at = datetime.now(UTC)
                encadrant.is_active = True
            compte.manager_id = encadrant.id

            consentement = session.scalar(
                select(Consent).where(Consent.employee_id == EMPLOYEE)
            )
            if consentement is None:
                consentement = Consent(
                    id=_uuid_stable("consent"),
                    employee_id=EMPLOYEE,
                    collect=True,
                    share_with_supervisor=True,
                    ai_transfer=True,
                )
                session.add(consentement)
            else:
                consentement.collect = True
                consentement.share_with_supervisor = True
                consentement.ai_transfer = True

            skill = session.scalar(select(Skill).where(Skill.code == CODE))
            if skill is None:
                raise SystemExit(f"Competence absente dans l'organisation de test : « {CODE} ».")

            estimation = session.scalar(
                select(SkillEstimate).where(
                    SkillEstimate.employee_id == EMPLOYEE,
                    SkillEstimate.skill_id == skill.id,
                )
            )
            if estimation is None:
                session.add(
                    SkillEstimate(
                        id=_uuid_stable("estimation"),
                        employee_id=EMPLOYEE,
                        skill_id=skill.id,
                        level=2,
                        target=4,
                        confidence=0.4,
                        trend=0,
                        source=SkillSource.OBSERVED,
                    )
                )

            ecart = session.scalar(
                select(SkillGap).where(
                    SkillGap.employee_id == EMPLOYEE,
                    SkillGap.skill_id == skill.id,
                )
            )
            if ecart is None:
                session.add(
                    SkillGap(
                        id=_uuid_stable("ecart"),
                        employee_id=EMPLOYEE,
                        skill_id=skill.id,
                        current_level=2,
                        target_level=4,
                        basis=GapBasis.VERIFIED,
                        priority=GapPriority.HIGH,
                        priority_updated_at=datetime.now(UTC),
                        confidence=0.4,
                        inference=(
                            "Le niveau observe reste inferieur a la cible du poste : "
                            "le deficit est verifie par l'ecart enregistre."
                        ),
                        sources=["COLLECTOR"],
                        recommended_formats=["AI_TUTORED"],
                        status=GapLifecycle.NOUVEAU,
                        detected_at=datetime.now(UTC),
                        inference_origin=InferenceOrigin.DETERMINISTE,
                        catalogue_version="2.1.0",
                    )
                )
            session.commit()
            print(f"compte pret : {EMAIL} / {MOT_DE_PASSE} (organisation {SLUG})")
            print(f"encadrant pret : {EMAIL_ENCADRANT} / {MOT_DE_PASSE}")
    finally:
        session.close()


if __name__ == "__main__":
    preparer()
