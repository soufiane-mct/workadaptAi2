"""Point d'entrée de l'API WorkAdapt AI."""

import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import func, select, text

from app.api.v1 import router as v1_router
from app.core.config import settings
from app.core.db import SessionLocal
from app.core.metrics import middleware_latence
from app.core.production_guard import verifier as verifier_configuration
from app.core.security import TokenError, decode_access_token, organization_from_token
from app.core.session_cookies import lire_cookie_acces
from app.core.tenant import TenantNonDefini, contexte_installation, contexte_organization


@asynccontextmanager
async def cycle_de_vie(_: FastAPI) -> AsyncIterator[None]:
    """Démarrage et arrêt du service.

    La configuration est **vérifiée avant** que le service ne serve quoi que
    ce soit : en production, une configuration invalide empêche le démarrage
    (secret de signature de développement, session en jetons lisibles, clé du
    fournisseur IA absente, origine locale en CORS). Le refus est explicite
    et énumère toutes les anomalies.
    """
    verifier_configuration()
    yield


app = FastAPI(
    title="WorkAdapt API",
    version="0.1.0",
    lifespan=cycle_de_vie,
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


def _organisation_de_la_requete(request: Request) -> uuid.UUID | None:
    """Organisation de la requête, déduite du jeton d'accès présenté.

    Le jeton est signé par le serveur : le client ne choisit pas
    l'organisation dans laquelle il veut être lu. Un jeton qui n'en porte
    pas — un jeton de synchronisation de poste, ou un jeton trop ancien —
    ne donne aucune organisation : la requête reste alors sans périmètre,
    et toute lecture de donnée cloisonnée échoue.

    La session par cookie `httpOnly` passe par le même chemin : le cookie
    porte le même jeton d'accès, et il n'est lu qu'ici, par le serveur.
    """
    entete = request.headers.get("authorization")
    jeton: str | None = None
    if entete:
        morceaux = entete.split(None, 1)
        if len(morceaux) == 2 and morceaux[0].lower() == "bearer":
            jeton = morceaux[1].strip()
    if jeton is None:
        jeton = lire_cookie_acces(request)
    if not jeton:
        return None
    try:
        payload = decode_access_token(jeton)
    except TokenError:
        return None
    return organization_from_token(payload)


@app.middleware("http")
async def middleware_organisation(request: Request, call_next: Any) -> Any:
    """Pose le cloisonnement par organisation **avant** toute lecture en base.

    Le filtre global de `app.core.tenant` refuse toute lecture de donnée
    cloisonnée sans organisation courante. Ce middleware fournit cette
    organisation dès le début de la requête : elle est déduite du jeton
    signé, jamais d'un paramètre.

    Le contexte est **restauré** à la sortie de la requête : une
    requête ne peut pas laisser son organisation déformée pour la
    suivante.
    """
    organisation = _organisation_de_la_requete(request)
    if organisation is None:
        return await call_next(request)
    with contexte_organization(organisation):
        return await call_next(request)


@app.exception_handler(TenantNonDefini)
def _erreur_cloisonnement(request: Request, error: TenantNonDefini) -> JSONResponse:
    """Erreur de cloisonnement : un défaut du serveur, pas une faute d'usage.

    Elle est renvoyée explicitement, en français, pour que l'incident
    soit diagnosticable. Elle ne peut pas se produire en fonctionnement
    normal : une donnée cloisonnée n'est jamais lue sans organisation.
    """
    return JSONResponse(
        status_code=500,
        content={"detail": "Le périmètre de l'entreprise n'a pas pu être établi."},
    )


@app.get("/health", tags=["système"])
def health() -> dict[str, Any]:
    """Sonde de santé : base de données, worker et socle LLM.

    La réponse décrit l'**état réel** du service. Elle ne contient aucun
    secret : ni clé d'API, ni contenu, ni donnée personnelle. Le quota LLM
    y est indiqué sous forme de compteurs et de plafonds, jamais de
    jeton d'authentification.

    La session de base est **tenue ouverte pendant toute la sonde**, puis
    fermée avec le bloc. Utiliser la session *après* la sortie du bloc
    la rouvrait sur une nouvelle connexion, dont la transaction ne serait
    jamais terminée : la connexion resterait « idle in transaction » et
    retiendrait des verrous sur la base — ce qui bloque, entre autres,
    le vidage des tables entre deux tests.

    La sonde ne présente pas de jeton : elle travaille donc dans le
    périmètre de l'**organisation de l'installation**, qui est
    explicitement déclaré ici.
    """
    with SessionLocal() as session, contexte_installation(session):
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
                select(func.count(AgentJob.id)).where(AgentJob.status == AgentJobStatus.PENDING)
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
                "donnees_reelles_autorisees": sante.get("donnees_reelles_autorisees", False),
                "quota": quota_llm.resume(session),
            }
        except Exception:  # pragma: no cover - jamais de health cassé
            etat["llm"] = {"fournisseur": "groq", "configure": False, "quota": None}

    return etat
