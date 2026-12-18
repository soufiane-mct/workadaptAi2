"""Prépare un compte **synthétique** pour la preuve de bout en bout de la veille.

Ce script ne modifie **aucun** enregistrement existant en dehors de son
propre compte de preuve : il ajoute (ou rafraîchit) un collaborateur
synthétique `emp-t7-veille`, son profil et deux estimations — sur Angular
et DevOps — dans l'organisation synthétique `preuve-t7`. Aucun écart n'est
créé ici : c'est la preuve HTTP qui les produira (ou les retrouvera).

Il n'est pas un script de production : c'est un **outil de preuve**, au même
titre que `prep_tuteur_e2e.py`.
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
    EmployeeProfile,
    Organization,
    Skill,
    SkillEstimate,
    User,
)
from app.models.enums import (  # noqa: E402
    Domain,
    Role,
    RoleSource,
    SkillSource,
)

#: Slug de l'organisation **synthétique** qui porte la preuve.
SLUG = "preuve-t7"

#: Identifiant du collaborateur de la preuve.
EMPLOYEE = "emp-t7-veille"

#: Adresse du compte de la preuve.
EMAIL = "veille.e2e@exemple.invalid"

#: Mot de passe du compte de la preuve — **synthétique**, sans valeur réelle,
#: propre à la base de développement.
MOT_DE_PASSE = "VeilleE2E!2026"

#: Compétences suivies : deux compétences distinctes qui portent chacune des
#: exigences de marché réelles dans l'organisation synthétique.
CODES = ("angular", "devops")


def _uuid_stable(nom: str) -> uuid.UUID:
    """Identifiant stable : le script est rejouable sans dupliquer."""
    return uuid.uuid5(uuid.NAMESPACE_URL, f"workadapt:veille-e2e:{nom}")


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
                    full_name="Veille Preuve",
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

            profil = session.scalar(
                select(EmployeeProfile).where(EmployeeProfile.employee_id == EMPLOYEE)
            )
            if profil is None:
                session.add(
                    EmployeeProfile(
                        id=_uuid_stable("profil"),
                        user_id=compte.id,
                        employee_id=EMPLOYEE,
                        first_name="Veille",
                        last_name="Preuve",
                        email=EMAIL,
                        department="Exploitation",
                        job_title="Developpeur",
                        domain=Domain.DEV,
                        tools=["Angular", "Docker"],
                        goals="Suivre les exigences de marche sur Angular et DevOps.",
                        past_trainings=[],
                        preferences={"language": "fr"},
                    )
                )

            for code in CODES:
                skill = session.scalar(select(Skill).where(Skill.code == code))
                if skill is None:
                    raise SystemExit(
                        f"Competence absente dans l'organisation de test : « {code} »."
                    )
                estimation = session.scalar(
                    select(SkillEstimate).where(
                        SkillEstimate.employee_id == EMPLOYEE,
                        SkillEstimate.skill_id == skill.id,
                    )
                )
                if estimation is None:
                    session.add(
                        SkillEstimate(
                            id=_uuid_stable(f"estimation-{code}"),
                            employee_id=EMPLOYEE,
                            skill_id=skill.id,
                            level=2,
                            target=4,
                            confidence=0.4,
                            trend=0,
                            source=SkillSource.OBSERVED,
                        )
                    )
            session.commit()
            print(
                f"compte pret : {EMAIL} / {MOT_DE_PASSE} "
                f"(organisation {SLUG}, employe {EMPLOYEE})"
            )
            print(f"competences suivies : {', '.join(CODES)}")
    finally:
        session.close()


if __name__ == "__main__":
    preparer()
