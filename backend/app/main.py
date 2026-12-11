"""Point d'entrée de l'API WorkAdapt AI."""

from typing import Any

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import func, select, text

from app.api.v1 import router as v1_router
from app.core.config import settings
from app.core.db import SessionLocal
from app.core.metrics import middleware_latence

app = FastAPI(
    title="WorkAdapt API",
    version="0.1.0",
    description=(
        "API du produit WorkAdapt AI : compétences, formations, évaluations et "
        "certification. Les règles métier et le filtrage par propriétaire sont "
        "appliqués côté serveur."
    ),
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Chaque appel est chronométré : le KPI « Temps de réponse API » est observé,
# jamais recopié d'une valeur de démonstration.
app.middleware("http")(middleware_latence)

app.include_router(v1_router)


@app.get("/health", tags=["système"])
def health() -> dict[str, Any]:
    """Sonde de santé : base de données, worker et socle LLM.

    La réponse décrit l'**état réel** du service. Elle ne contient aucun
    secret : ni clé d'API, ni contenu, ni donnée personnelle. Le quota LLM
    y est indiqué sous forme de compteurs et de plafonds, jamais de
    jeton d'authentification.

    La session de base est **tenue ouverte pendant toute la sonde**, puis
    fermée avec le bloc. Utiliser la session *après* la sortie du bloc la
    rouvrait sur une nouvelle connexion, dont la transaction ne serait
    jamais terminée : la connexion resterait « idle in transaction » et
    retiendrait des verrous sur la base — ce qui bloque, entre autres,
    le vidage des tables entre deux tests.
    """
    with SessionLocal() as session:
        session.execute(text("SELECT 1"))

        etat: dict[str, Any] = {
            "status": "ok",
            "database": "up",
            "environment": settings.app_env,
        }

        # Worker : la file est-elle treatmentable ? Un worker arrêté ne rend
        # pas le service inutilisable : les travaux restent en attente.
        try:
            from app.models import AgentJob
            from app.models.enums import AgentJobStatus

            en_attente = session.scalar(
                select(func.count(AgentJob.id)).where(
                    AgentJob.status == AgentJobStatus.PENDING
                )
            )
            etat["worker"] = {"file": "up", "jobs_en_attente": int(en_attente or 0)}
        except Exception:  # pragma: no cover - la base est déjà vérifiée
            etat["worker"] = {"file": "indisponible", "jobs_en_attente": 0}

        # Socle LLM : configuration, quotas consommés, circuit.
        try:
            from app.services.llm import quota as quota_llm
            from app.services.llm import sante_llm

            sante = sante_llm()
            etat["llm"] = {
                "fournisseur": sante.get("fournisseur", "groq"),
                "configure": sante.get("configure", False),
                "circuit_ouvert": sante.get("circuit_ouvert", False),
                # Tant que la rétention zéro n'est pas prouvée, les agents ne
                # reçoivent que des contenus synthétiques.
                "donnees_reelles_autorisees": sante.get(
                    "donnees_reelles_autorisees", False
                ),
                "quota": quota_llm.resume(session),
            }
        except Exception:  # pragma: no cover - jamais de health cassé
            etat["llm"] = {"fournisseur": "groq", "configure": False, "quota": None}

    return etat
