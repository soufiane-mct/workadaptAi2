"""Prépare un compte **synthétique** pour la preuve de bout en bout de la relecture.

Ce script ne modifie **aucun** enregistrement existant en dehors de son
propre compte de preuve : il ajoute (ou rafraîchit) un collaborateur
synthétique `emp-t7-relecture`, son profil, son consentement au transfert IA
(chemin synthétique), son encadrant de preuve et un écart vérifié sur
Angular, dans l'organisation synthétique `preuve-t7`.

Il n'est pas un script de production : c'est un **outil de preuve**, au même
titre que `prep_tuteur_e2e.py` et `prep_veille_e2e.py`.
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
)

#: Slug de l'organisation **synthétique** qui porte la preuve.
SLUG = "preuve-t7"

#: Identifiant du collaborateur de la preuve.
EMPLOYEE = "emp-t7-relecture"

#: Adresse du compte de la preuve.
EMAIL = "relecture.e2e@exemple.invalid"

#: Adresse du compte encadrant de la preuve (déjà créé par la preuve tuteur).
EMAIL_ENCADRANT = "encadrant.e2e@exemple.invalid"

#: Mots de passe des comptes **synthétiques**, propres à la base de développement.
MOT_DE_PASSE = "RelectureE2E!2026"
MOT_DE_PASSE_ENCADRANT = "TuteurE2E!2026"

#: Compétence visée par l'écart vérifié.
CODE = "angular"


def _uuid_stable(nom: str) -> uuid.UUID:
    """Identifiant stable : le script est rejouable sans dupliquer."""
    return uuid.uuid5(uuid.NAMESPACE_URL, f"workadapt:relecture-e2e:{nom}")


def preparer() -> None:
    session = SessionLocal()
    try:
        organisation = session.scalar(select(Organization).where(Organization.slug == SLUG))
        if organisation is None:
            raise SystemExit(f"Organisation de test absente : « {SLUG} ».")
        with contexte_organization(organisation.id):
            encadrant = session.scalar(
                select(User).where(User.email == EMAIL_ENCADRANT)
            )
            if encadrant is None:
                encadrant = User(
                    id=_uuid_stable("encadrant"),
                    email=EMAIL_ENCADRANT,
                    password_hash=hash_password(MOT_DE_PASSE_ENCADRANT),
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
                encadrant.password_hash = hash_password(MOT_DE_PASSE_ENCADRANT)
                encadrant.role = Role.MANAGER
                encadrant.role_source = RoleSource.ADMIN
                encadrant.role_validated_at = datetime.now(UTC)
                encadrant.is_active = True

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
                    full_name="Relecture Preuve",
                    department="Exploitation",
                    job_title="Developpeur",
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
            compte.manager_id = encadrant.id

            profil = session.scalar(
                select(EmployeeProfile).where(EmployeeProfile.employee_id == EMPLOYEE)
            )
            if profil is None:
                session.add(
                    EmployeeProfile(
                        id=_uuid_stable("profil"),
                        user_id=compte.id,
                        employee_id=EMPLOYEE,
                        first_name="Relecture",
                        last_name="Preuve",
                        email=EMAIL,
                        department="Exploitation",
                        job_title="Developpeur",
                        domain=Domain.DEV,
                        tools=["Angular"],
                        goals="Faire relire qualitativement une reponse libre d'evaluation.",
                        past_trainings=[],
                        preferences={"language": "fr"},
                    )
                )

            consentement = session.scalar(
                select(Consent).where(Consent.employee_id == EMPLOYEE)
            )
            if consentement is None:
                session.add(
                    Consent(
                        id=_uuid_stable("consent"),
                        employee_id=EMPLOYEE,
                        collect=True,
                        share_with_supervisor=True,
                        ai_transfer=True,
                    )
                )
            else:
                consentement.collect = True
                consentement.share_with_supervisor = True
                consentement.ai_transfer = True

            skill = session.scalar(select(Skill).where(Skill.code == CODE))
            if skill is None:
                raise SystemExit(
                    f"Competence absente dans l'organisation de test : « {CODE} »."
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
                        recommended_formats=["PRACTICAL"],
                        status=GapLifecycle.NOUVEAU,
                        detected_at=datetime.now(UTC),
                        inference_origin=InferenceOrigin.DETERMINISTE,
                        catalogue_version="2.1.0",
                    )
                )
            session.commit()
            print(
                f"compte pret : {EMAIL} / {MOT_DE_PASSE} "
                f"(organisation {SLUG}, employe {EMPLOYEE})"
            )
            print(f"encadrant pret : {EMAIL_ENCADRANT} / {MOT_DE_PASSE_ENCADRANT}")
            print(f"ecart verifie : {CODE} (2 -> 4)")
    finally:
        session.close()


if __name__ == "__main__":
    preparer()
