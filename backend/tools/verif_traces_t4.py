"""Relit les traces d'execution reelles de la journee, pour le compte rendu.

Usage :
    python -m tools.verif_traces_t4
"""

from __future__ import annotations

import sys
from datetime import UTC, datetime

from sqlalchemy import select

from app.core.db import SessionLocal
from app.core.tenant import contexte_installation
from app.models import AgentArtifact, AgentJob, AgentRun

EMPLOYEE = "emp-t4-preuve"


def main() -> int:  # pragma: no cover - outil de preuve
    """Affiche les traces de la journee."""
    session = SessionLocal()
    try:
        with contexte_installation(session):
            debut = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
            runs = session.scalars(
                select(AgentRun)
                .where(AgentRun.started_at >= debut)
                .order_by(AgentRun.started_at)
            ).all()
            print(f"executions du jour : {len(runs)}")
            total_tokens = 0
            total_cout = 0.0
            for run in runs:
                job = session.scalar(select(AgentJob).where(AgentJob.id == run.job_id))
                artefact = session.scalar(
                    select(AgentArtifact).where(AgentArtifact.run_id == run.id)
                )
                total_tokens += run.tokens_in + run.tokens_out
                total_cout += run.cost_usd
                print("-" * 76)
                print(f"agent            : {run.agent_name}")
                print(f"modele           : {run.model}")
                print(f"statut           : {run.status.value}")
                print(f"prompt           : version {run.prompt_version} / {run.prompt_sha256}")
                print(f"tokens           : {run.tokens_in} entree + {run.tokens_out} sortie")
                print(f"cout             : {run.cost_usd:.9f} USD")
                print(f"latence          : {run.latency_ms} ms")
                print(f"empreinte entree : {run.input_sha256}")
                print(f"empreinte sortie : {run.output_sha256}")
                print(f"demarre le       : {run.started_at.isoformat()}")
                if job is not None:
                    print(f"job              : {job.id} / {job.status.value} / {job.error_code}")
                    print(f"collaborateur    : {job.employee_id}")
                print(f"artefact         : {'oui' if artefact is not None else 'non'}")
            print("-" * 76)
            print(f"total requetes   : {len(runs)}")
            print(f"total tokens     : {total_tokens}")
            print(f"total cout       : {total_cout:.9f} USD")
            return 0
    finally:
        session.close()


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
