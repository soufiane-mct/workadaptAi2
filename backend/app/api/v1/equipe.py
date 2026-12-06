"""Espace d'encadrement : ce que l'encadrant lit de son équipe.

Les compétences d'un collaborateur ne sont pas exposées par l'endpoint
personnel `/profil/competences`, qui ne renvoie que celles du collaborateur
connecté. Sans surface dédiée, l'encadrant ne pouvait pas lire les niveaux
de son équipe : la fiche d'équipe affichait « Niveau non évalué » alors que
le collaborateur était certifié.

Cette route expose les compétences **des membres de l'équipe**, avec les
mêmes règles que les résultats d'équipe :

- l'encadrant ne voit que ses collaborateurs directs ;
- le consentement de partage est exigé, son retrait suspend la projection ;
- l'administrateur de la plateforme conserve l'autorité globale ;
- le collaborateur et les ressources humaines n'ont pas accès à cet espace.

Le contrat reste celui du collaborateur : une compétence déclarée mais non
évaluée est renvoyée avec `level = None`. Elle n'est jamais présentée comme
une maîtrise parce que l'encadrant la lit.
"""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import require_validated_account
from app.core.db import get_db
from app.models import User
from app.models.enums import Role
from app.schemas.skills import TeamSkillOut
from app.schemas.team import TeamMemberOut
from app.services import equipe as equipe_service
from app.services import skills as skills_service

router = APIRouter(prefix="/equipe", tags=["equipe"])


@router.get("/membres", response_model=list[TeamMemberOut])
def lister_membres_de_l_equipe(
    current_user: User = Depends(require_validated_account),
    session: Session = Depends(get_db),
) -> list[TeamMemberOut]:
    """Collaborateurs directs de l'encadrant.

    L'identité professionnelle vient du compte : l'interface ne la devine
    jamais à partir d'un résultat. L'administrateur de la plateforme lit
    l'ensemble des collaborateurs ; le collaborateur et les ressources
    humaines n'ont pas accès à cet espace nominatif.
    """
    if current_user.role == Role.MANAGER:
        comptes = equipe_service.membres_de(session, current_user)
    elif current_user.role == Role.ADMIN:
        comptes = list(
            session.scalars(
                select(User)
                .where(User.role == Role.EMPLOYEE, User.employee_id.is_not(None))
                .order_by(User.full_name)
            ).all()
        )
    else:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cet espace d’équipe est réservé à l’encadrant et à l’administrateur.",
        )

    return [
        TeamMemberOut(
            employee_id=compte.employee_id,
            full_name=compte.full_name,
            department=compte.department,
            job_title=compte.job_title,
            status="ACTIVE" if compte.is_active else "DISABLED",
        )
        for compte in comptes
        if compte.employee_id
    ]


@router.get("/competences", response_model=list[TeamSkillOut])
def lister_competences_de_l_equipe(
    current_user: User = Depends(require_validated_account),
    session: Session = Depends(get_db),
) -> list[TeamSkillOut]:
    """Compétences suivies des membres de l'équipe de l'encadrant."""
    identifiants: list[str] | None
    if current_user.role == Role.MANAGER:
        identifiants = equipe_service.collaborateurs_partageant(session, current_user)
    elif current_user.role == Role.ADMIN:
        identifiants = None
    else:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cet espace de compétences est réservé à l’encadrant et à l’administrateur.",
        )

    return skills_service.competences_de_l_equipe(session, identifiants)
