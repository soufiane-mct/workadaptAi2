"""Contrats de l'espace d'encadrement."""

from pydantic import BaseModel


class TeamMemberOut(BaseModel):
    """Collaborateur direct d'un encadrant.

    L'identité professionnelle est celle du compte : elle permet à
    l'encadrant de reconnaître ses collaborateurs sans que l'interface ait
    à deviner un nom à partir d'un résultat.
    """

    employee_id: str
    full_name: str
    department: str | None = None
    job_title: str | None = None
    status: str = "ACTIVE"
