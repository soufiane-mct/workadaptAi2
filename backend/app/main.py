"""Point d'entrée de l'API WorkAdapt AI."""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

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
def health() -> dict[str, str]:
    """Sonde de santé : vérifie que la base répond."""
    with SessionLocal() as session:
        session.execute(text("SELECT 1"))
    return {"status": "ok", "database": "up", "environment": settings.app_env}
