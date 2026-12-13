"""Schémas de l'état réel des agents.

Ces schémas décrivent ce que la **file** a réellement fait : ils ne
contiennent aucun contenu produit, aucun nom de collaborateur et aucune
donnée personnelle. Un administrateur surveille l'infrastructure, pas la
vie professionnelle des personnes.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, Field


class AgentRunStateOut(BaseModel):
    """État d'un agent, agrégé depuis `agent_jobs` et `agent_runs`."""

    name: str
    version: int
    purpose: str = ""
    model: str
    #: `QUOTIDIEN`, `A_LA_DEMANDE` ou `ADMIN`.
    trigger: str
    citation_policy: str
    #: `RUNNING`, `PENDING`, `ERROR` ou `IDLE` — dérivé des jobs réels.
    status: str
    pending: int = 0
    running: int = 0
    succeeded: int = 0
    failed: int = 0
    cancelled: int = 0
    last_job_at: datetime | None = None
    last_run_at: datetime | None = None
    last_error: str | None = None
    average_duration_ms: int | None = None
    success_rate: float | None = None


class AgentJobOut(BaseModel):
    """Un job réel, sans charge utile ni donnée personnelle."""

    id: uuid.UUID
    agent_name: str
    status: str
    created_at: datetime
    started_at: datetime | None = None
    attempts: int = 0
    duration_ms: int | None = None
    error_code: str | None = None


class AgentsOverviewOut(BaseModel):
    """Vue d'ensemble opérationnelle, réservée aux rôles d'administration."""

    generated_at: datetime
    #: Le fournisseur LLM est-il configuré ? (clé présente)
    llm_configured: bool
    #: Les données réelles sont-elles autorisées ? (garde de confidentialité)
    real_data_allowed: bool
    agents: list[AgentRunStateOut] = Field(default_factory=list)
    jobs: list[AgentJobOut] = Field(default_factory=list)
    totals: dict[str, int] = Field(default_factory=dict)


class CertificateVerificationOut(BaseModel):
    """Résultat de vérification d'un certificat par son numéro de série."""

    #: `VALIDE`, `REVOQUE` ou `INCONNU`.
    status: str
    serial: str
    skill_label: str | None = None
    formation_title: str | None = None
    issued_at: datetime | None = None
    revoked_at: datetime | None = None
