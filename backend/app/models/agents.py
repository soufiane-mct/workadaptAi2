"""Tables des agents : prompts, file de travail, exécutions, productions.

Quatre tables, et quatre responsibilities distinctes :

- `agent_prompts` — la version d'un prompt et son empreinte. Un prompt
  utilisé est **conservé** : on doit pouvoir relire ce qui a produit une
  sortie ;
- `agent_jobs` — la file de travail. Un job est idempotent : le même
  contenu ne déclenche pas deux exécutions ;
- `agent_runs` — une exécution. Elle porte le modèle **réellement** utilisé,
  la version et l'empreinte du prompt, les empreintes de l'entrée et de la
  sortie, les tokens, le coût et la latence. Elle ne porte **ni** la charge
  utile ni la clé d'API ;
- `agent_artifacts` — ce qu'un agent a produit. Le contenu y est conservé,
  **après** validation par le schéma : une sortie non conforme n'arrive
  jamais ici.

Aucune de ces tables ne stocke de secret. Aucune ne stocke de donnée
personnelle en clair dans un journal : les artefacts sont des contenus
métier, rattachés à un collaborateur par `employee_id`.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import (
    Base,
    JSONType,
    TenantMixin,
    TimestampMixin,
    UUIDPrimaryKeyMixin,
    enum_type,
)
from app.models.enums import AgentJobStatus, AgentRunStatus


class AgentPrompt(Base, UUIDPrimaryKeyMixin):
    """Version conservée d'un prompt d'agent.

    Le contenu est conservé : c'est la seule façon de relire, des mois
    plus tard, ce qui a produit une sortie. L'empreinte sert à vérifier
    qu'un prompt a changé sans que sa version soit incrémentée.
    """

    __tablename__ = "agent_prompts"
    __table_args__ = (
        UniqueConstraint("agent_name", "version", name="uq_agent_prompts_name_version"),
    )

    #: Nom technique de l'agent.
    agent_name: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    #: Version du prompt.
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    #: Nom du fichier de prompt.
    file_name: Mapped[str] = mapped_column(String(160), nullable=False)
    #: SHA-256 du contenu du prompt.
    sha256: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    #: Contenu du prompt.
    content: Mapped[str] = mapped_column(Text, nullable=False)
    #: Date de mise en service de cette version.
    activated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class AgentJob(Base, UUIDPrimaryKeyMixin, TimestampMixin, TenantMixin):
    """Un travail en attente ou en cours.

    `dedup_key` rend la file **idempotente** : deux depositing du même
    travail ne créent qu'une exécution. C'est ce qui permet de rejouer un
    job sans consommer de quota deux fois.

    L'idempotence est **propre à une entreprise** : deux entreprises
    peuvent produire exactement la même charge utile sans se cannibaliser
    mutuellement les travaux, et chacune ne déclenche qu'une fois son
    propre appel.
    """

    __tablename__ = "agent_jobs"
    __table_args__ = (
        UniqueConstraint(
            "organization_id",
            "dedup_key",
            name="uq_agent_jobs_dedup_key",
        ),
        Index("ix_agent_jobs_status_available", "status", "available_at"),
    )

    #: Nom de l'agent à exécuter.
    agent_name: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    #: Collaborateur concerné, quand le job en vise un.
    employee_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    #: Clé d'idempotence : empreinte de l'entrée normalisée.
    dedup_key: Mapped[str] = mapped_column(String(64), nullable=False)
    #: Charge utile transmise à l'agent. Pseudonymisée avant écriture.
    payload: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False, default=dict)
    #: État du job.
    status: Mapped[AgentJobStatus] = mapped_column(
        enum_type(AgentJobStatus, "agent_job_status"), nullable=False
    )
    #: Nombre de tentatives déjà.consommées.
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    #: Date à partir de laquelle le job peut être repris.
    available_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )
    #: Worker qui traite le job, pour éviter qu'un autre ne le prenne.
    locked_by: Mapped[str | None] = mapped_column(String(80), nullable=True)
    #: Date de prise du job.
    locked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    #: Code de la dernière erreur. Jamais de contenu, jamais de donnée.
    error_code: Mapped[str | None] = mapped_column(String(60), nullable=True)
    #: Exécution produite par ce job, s'il y en a une.
    run_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("agent_runs.id", ondelete="SET NULL"), nullable=True
    )


class AgentRun(Base, UUIDPrimaryKeyMixin, TenantMixin):
    """Une exécution d'agent, mesurée et traçable.

    La ligne est la preuve de ce qui s'est passé : quel modèle a
    répondu, avec quel prompt, sur quelle empreinte d'entrée, avec
    combien de tokens, pour quel coût, en combien de temps.
    """

    __tablename__ = "agent_runs"

    #: Exécution du job, quand elle existe.
    job_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("agent_jobs.id", ondelete="SET NULL"), nullable=True, index=True
    )
    #: Nom de l'agent.
    agent_name: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    #: Modèle **réellement** utilisé (il peut différer du modèle demandé
    #: en cas de repli).
    model: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    #: Version du prompt utilisée.
    prompt_version: Mapped[int] = mapped_column(Integer, nullable=False)
    #: Empreinte du prompt utilisé.
    prompt_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    #: Empreinte de l'entrée pseudonymisée.
    input_sha256: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    #: Empreinte de la sortie validée.
    output_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    #: Tokens d'entrée, mesurés par le fournisseur.
    tokens_in: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    #: Tokens de sortie, mesurés par le fournisseur.
    tokens_out: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    #: Coût réel, en dollars US, calculé à partir des tarifs configurés.
    cost_usd: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    #: Latence de l'appel, en millisecondes.
    latency_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    #: État de l'exécution.
    status: Mapped[AgentRunStatus] = mapped_column(
        enum_type(AgentRunStatus, "agent_run_status"), nullable=False, index=True
    )
    #: Code d'erreur, sans contenu ni donnée personnelle.
    error_code: Mapped[str | None] = mapped_column(String(60), nullable=True)
    #: Date de début de l'exécution.
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )
    #: Date de fin de l'exécution.
    finished_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class AgentArtifact(Base, UUIDPrimaryKeyMixin, TenantMixin):
    """Ce qu'un agent a produit, après validation.

    Le contenu est **validé par le schéma** avant d'être écrit : une
    sortie non conforme n'arrive jamais ici. Le contenu porte la
    pseudonymisation tant qu'il n'a pas été restitué côté serveur.
    """

    __tablename__ = "agent_artifacts"

    #: Exécution productrice.
    run_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("agent_runs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    #: Nom de l'agent.
    agent_name: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    #: Collaborateur concerné.
    employee_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    #: Nature de la production : `inference`, `plan`, `programme`…
    kind: Mapped[str] = mapped_column(String(60), nullable=False, index=True)
    #: Contenu produit, déjà validé.
    content: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False, default=dict)
    #: Empreinte du contenu.
    sha256: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    #: Date de production.
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
