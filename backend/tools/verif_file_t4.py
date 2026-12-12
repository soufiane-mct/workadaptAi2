"""Etat de la file d'agents et du quota, pour la recette T4.

Usage :
    python -m tools.verif_file_t4
"""

from __future__ import annotations

import sys

from sqlalchemy import select

from app.core.db import SessionLocal
from app.core.tenant import contexte_installation
from app.models import AgentJob, AgentRun
from app.models.enums import AgentJobStatus
from app.services.llm import quota


def main() -> int:  # pragma: no cover - outil de preuve
    """Affiche la file et le quota."""
    session = SessionLocal()
    try:
        with contexte_installation(session):
            jobs = session.scalars(
                select(AgentJob).order_by(AgentJob.created_at)
            ).all()
            print(f"travaux en base : {len(jobs)}")
            for job in jobs:
                print(
                    f"  {job.id} | {job.agent_name:<18} | "
                    f"{job.status.value:<10} | {job.error_code} | "
                    f"employe={job.employee_id} | run={job.run_id}"
                )
            en_attente = sum(1 for j in jobs if j.status == AgentJobStatus.PENDING)
            print(f"en attente : {en_attente}")

            runs = session.scalars(select(AgentRun)).all()
            print(f"executions en base : {len(runs)}")

            resume = quota.resume(session)
            print()
            for cle in sorted(resume):
                print(f"  {cle:<22}: {resume[cle]}")
            return 0
    finally:
        session.close()


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
