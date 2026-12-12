"""Recette HTTP reelle du lot T4 : les routes d'agents et de consentements.

Le script utilise `httpx` : la reponse est decodee en UTF-8, sans passer
par la console PowerShell (qui massacrait les accents).

Usage :
    python -m tools.recette_http_t4
"""

from __future__ import annotations

import sys

import httpx

from app.core.config import settings

BASE = "http://127.0.0.1:8010"
EMAIL = "soufiane.mechta@workadapt.demo"
#: Le mot de passe de recette vient de la **configuration du serveur** :
#: il n'est ecrit dans aucun fichier de preuve.
MOT_DE_PASSE = settings.seed_password


def main() -> int:  # pragma: no cover - outil de preuve
    """Interroge l'API de recette et affiche les reponses."""
    with httpx.Client(base_url=BASE, timeout=30.0) as client:
        reponse = client.post(
            "/api/v1/auth/login",
            json={"email": EMAIL, "password": MOT_DE_PASSE},
        )
        reponse.raise_for_status()
        entetes = {"Authorization": f"Bearer {reponse.json()['access_token']}"}

        print("=" * 76)
        print("GET /api/v1/profil/consentements")
        print("=" * 76)
        r = client.get("/api/v1/profil/consentements", headers=entetes)
        print(f"statut HTTP : {r.status_code}")
        for cle, valeur in r.json().items():
            print(f"  {cle:<22}: {valeur!r}")

        print()
        print("=" * 76)
        print("GET /api/v1/profil/agents/cv")
        print("=" * 76)
        r = client.get("/api/v1/profil/agents/cv", headers=entetes)
        print(f"statut HTTP : {r.status_code}")
        for cle, valeur in r.json().items():
            print(f"  {cle:<22}: {valeur!r}")

        print()
        print("=" * 76)
        print("POST /api/v1/profil/entretien/relance")
        print("=" * 76)
        r = client.post(
            "/api/v1/profil/entretien/relance",
            headers=entetes,
            json={
                "theme": "daily",
                "reponse": "Je fais beaucoup de choses, ca depend des jours.",
            },
        )
        print(f"statut HTTP : {r.status_code}")
        for cle, valeur in r.json().items():
            print(f"  {cle:<22}: {valeur!r}")

        print()
        print("=" * 76)
        print("GET /api/v1/profil/entretien/relance?theme=daily")
        print("=" * 76)
        r = client.get(
            "/api/v1/profil/entretien/relance",
            headers=entetes,
            params={"theme": "daily"},
        )
        print(f"statut HTTP : {r.status_code}")
        for cle, valeur in r.json().items():
            print(f"  {cle:<22}: {valeur!r}")

        print()
        print("=" * 76)
        print("GET /health")
        print("=" * 76)
        r = client.get("/health")
        sante = r.json()
        llm = sante.get("llm", {})
        print(f"statut HTTP        : {r.status_code}")
        print(f"fournisseur        : {llm.get('fournisseur')}")
        print(f"configure          : {llm.get('configure')}")
        print(f"circuit ouvert     : {llm.get('circuit_ouvert')}")
        print(f"donnees reelles OK : {llm.get('donnees_reelles_autorisees')}")
        print(f"quota              : {llm.get('quota')}")
        return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
