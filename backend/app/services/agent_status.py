"""État réel des agents, lu dans la file de travaux.

Ce module ne simule rien : chaque chiffre vient de `agent_jobs` ou de
`agent_runs`. Un agent sans travail apparaît `IDLE`, avec des compteurs à
zéro — jamais avec un faux taux de succès.

Trois règles :

1. **aucun contenu** — la charge utile des jobs n'est jamais exposée, et
   aucun nom de collaborateur n'est renvoyé : l'administrateur surveille
   l'infrastructure, pas les personnes ;
2. **aucune invention** — un agent déclaré mais jamais exécuté reste
   visible, avec `last_run_at = None` ;
3. **erreurs sûres** — seul le `error_code` est repris, jamais le message
   du fournisseur ni une trace technique.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import AgentJob, AgentRun
from app.models.enums import AgentJobStatus, AgentRunStatus
from app.schemas.agents_status import (
    AgentJobOut,
    AgentRunStateOut,
    AgentsOverviewOut,
)
from app.services import agent_registry
from app.services.llm.catalogue import modele_de

#: Déclencheur réel de chaque agent. Il décrit le **code existant**, pas une
#: intention : seul l'analyste est déposé par la boucle quotidienne.
_DECLENCHEURS: dict[str, str] = {
    "analyst": "QUOTIDIEN",
    "watch": "ADMIN",
}

#: Nombre de jobs récents exposés.
LIMITE_JOBS = 50


def _valeur(statut: Any) -> str:
    return str(getattr(statut, "value", statut))


def _arrondi(valeur: float | None) -> float | None:
    return None if valeur is None else round(float(valeur), 1)


def _compteurs(session: Session) -> dict[str, dict[str, int]]:
    """Compteurs par agent et par statut de job."""
    lignes = session.execute(
        select(AgentJob.agent_name, AgentJob.status, func.count()).group_by(
            AgentJob.agent_name, AgentJob.status
        )
    ).all()
    compteurs: dict[str, dict[str, int]] = {}
    for nom, statut, total in lignes:
        compteurs.setdefault(nom, {})[_valeur(statut)] = int(total)
    return compteurs


def _executions(session: Session) -> dict[str, dict[str, Any]]:
    """Agrégats d'exécution mesurés par le serveur."""
    lignes = session.execute(
        select(
            AgentRun.agent_name,
            AgentRun.status,
            func.count(),
            func.avg(AgentRun.latency_ms),
            func.max(AgentRun.started_at),
        ).group_by(AgentRun.agent_name, AgentRun.status)
    ).all()
    agregats: dict[str, dict[str, Any]] = {}
    for nom, statut, total, latence, dernier in lignes:
        entree = agregats.setdefault(
            nom,
            {
                "succeeded": 0,
                "failed": 0,
                "rejected": 0,
                "latence": [],
                "dernier": None,
            },
        )
        etat = _valeur(statut)
        cle = {"SUCCEEDED": "succeeded", "FAILED": "failed", "REJECTED": "rejected"}.get(etat)
        if cle is not None:
            entree[cle] = int(total)
        if latence is not None:
            entree["latence"].append(float(latence))
        if dernier is not None and (entree["dernier"] is None or dernier > entree["dernier"]):
            entree["dernier"] = dernier
    return agregats


def _dernieres_erreurs(session: Session) -> dict[str, str]:
    """Dernier code d'erreur par agent, sans contenu."""
    lignes = session.execute(
        select(AgentJob.agent_name, AgentJob.error_code, AgentJob.created_at)
        .where(
            AgentJob.status == AgentJobStatus.FAILED,
            AgentJob.error_code.is_not(None),
        )
        .order_by(AgentJob.created_at.desc())
    ).all()
    erreurs: dict[str, str] = {}
    for nom, code, _ in lignes:
        if nom not in erreurs and code:
            erreurs[nom] = str(code)
    return erreurs


def _derniers_jobs(session: Session) -> dict[str, datetime]:
    lignes = session.execute(
        select(AgentJob.agent_name, func.max(AgentJob.created_at)).group_by(AgentJob.agent_name)
    ).all()
    return {nom: instant for nom, instant in lignes if instant is not None}


def _etat_agent(nom: str, *, compteurs: dict[str, int], erreur: str | None) -> str:
    """État dérivé, dans l'ordre : en cours, en erreur, en attente, au repos."""
    del nom
    if compteurs.get("RUNNING", 0) > 0:
        return "RUNNING"
    if erreur:
        return "ERROR"
    if compteurs.get("PENDING", 0) > 0:
        return "PENDING"
    return "IDLE"


def apercu(session: Session) -> AgentsOverviewOut:
    """Construit la vue d'ensemble réelle des agents."""
    compteurs = _compteurs(session)
    executions = _executions(session)
    erreurs = _dernieres_erreurs(session)
    derniers_jobs = _derniers_jobs(session)

    agents: list[AgentRunStateOut] = []
    for agent in agent_registry.lister():
        par_statut = compteurs.get(agent.nom, {})
        execution = executions.get(agent.nom, {})
        reussis = int(execution.get("succeeded", 0))
        echoues = int(execution.get("failed", 0)) + int(execution.get("rejected", 0))
        termines = reussis + echoues
        latences = execution.get("latence") or []
        moyenne = round(sum(latences) / len(latences)) if latences else None
        agents.append(
            AgentRunStateOut(
                name=agent.nom,
                version=agent.version,
                purpose=agent.description,
                model=modele_de(agent.cle_modele).identifiant,
                trigger=_DECLENCHEURS.get(agent.nom, "A_LA_DEMANDE"),
                citation_policy=agent.politique_citations,
                status=_etat_agent(
                    agent.nom,
                    compteurs=par_statut,
                    erreur=erreurs.get(agent.nom),
                ),
                pending=int(par_statut.get("PENDING", 0)),
                running=int(par_statut.get("RUNNING", 0)),
                succeeded=int(par_statut.get("SUCCEEDED", 0)),
                failed=int(par_statut.get("FAILED", 0)),
                cancelled=int(par_statut.get("CANCELLED", 0)),
                last_job_at=derniers_jobs.get(agent.nom),
                last_run_at=execution.get("dernier"),
                last_error=erreurs.get(agent.nom),
                average_duration_ms=moyenne,
                success_rate=(
                    None if termines == 0 else round(100.0 * reussis / termines, 1)
                ),
            )
        )

    jobs: list[AgentJobOut] = []
    recents = list(
        session.scalars(
            select(AgentJob).order_by(AgentJob.created_at.desc()).limit(LIMITE_JOBS)
        ).all()
    )
    # La latence appartient à l'exécution, pas au job : elle est lue à part,
    # pour ne pas mêler deux entités dans une jointure que le filtre global
    # d'entreprise encadre différemment.
    latences: dict[Any, int] = {}
    identifiants_run = [job.run_id for job in recents if job.run_id is not None]
    if identifiants_run:
        for execution in session.scalars(
            select(AgentRun).where(AgentRun.id.in_(identifiants_run))
        ).all():
            if execution.latency_ms is not None:
                latences[execution.id] = int(execution.latency_ms)

    for job in recents:
        jobs.append(
            AgentJobOut(
                id=job.id,
                agent_name=job.agent_name,
                status=_valeur(job.status),
                created_at=job.created_at,
                started_at=job.locked_at,
                attempts=int(job.attempts or 0),
                duration_ms=latences.get(job.run_id) if job.run_id else None,
                error_code=job.error_code,
            )
        )

    totaux = {
        "jobs": len(jobs),
        "pending": sum(agent.pending for agent in agents),
        "running": sum(agent.running for agent in agents),
        "failed": sum(agent.failed for agent in agents),
        "succeeded": sum(agent.succeeded for agent in agents),
    }

    return AgentsOverviewOut(
        generated_at=datetime.now(UTC),
        llm_configured=bool(settings.llm_configure),
        real_data_allowed=bool(settings.llm_allow_real_data),
        agents=agents,
        jobs=jobs,
        totals=totaux,
    )
