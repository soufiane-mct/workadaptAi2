"""Verifie que les chaines francaises de l'API sont exactes, octet par octet.

La console PowerShell affiche les accents de travers (page de code locale).
Ce script ecrit la reponse HTTP dans un fichier **UTF-8 explicite** et
compare les chaines a celles du code source : il n'y a donc plus d'ambiguite.

Usage :
    python -m tools.verif_accents_t4
"""

from __future__ import annotations

import sys
from pathlib import Path

import httpx

from app.core.config import settings

BASE = "http://127.0.0.1:8010"
EMAIL = "soufiane.mechta@workadapt.demo"
#: Le mot de passe de recette vient de la **configuration du serveur** :
#: il n'est ecrit dans aucun fichier de preuve.
MOT_DE_PASSE = settings.seed_password
SORTIE = Path("C:/Users/LENOVO/AppData/Local/Temp/opencode/accents_t4.json")


def main() -> int:  # pragma: no cover - outil de preuve
    """Compare les chaines recues a celles attendues."""
    from app.agents import interviewer

    with httpx.Client(base_url=BASE, timeout=30.0) as client:
        reponse = client.post(
            "/api/v1/auth/login",
            json={"email": EMAIL, "password": MOT_DE_PASSE},
        )
        reponse.raise_for_status()
        entetes = {"Authorization": f"Bearer {reponse.json()['access_token']}"}

        statut = client.get("/api/v1/profil/agents/cv", headers=entetes).json()
        relance = client.get(
            "/api/v1/profil/entretien/relance",
            headers=entetes,
            params={"theme": "daily"},
        ).json()

    SORTIE.write_text(
        __import__("json").dumps(
            {"statut_agents": statut, "relance": relance}, ensure_ascii=False, indent=2
        ),
        encoding="utf-8",
    )

    print(f"reponse ecrite en UTF-8 : {SORTIE}")
    print()
    print("libelle de la relance attendue (source) :")
    print(f"  {interviewer.LIBELLE_DETERMINISTE!r}")
    print("libelle de la relance recue (API)        :")
    print(f"  {relance.get('libelle')!r}")
    conforme = relance.get("libelle") == interviewer.LIBELLE_DETERMINISTE
    print(f"identique : {conforme}")

    print()
    print("message de statut de l'agent (API) :")
    print(f"  {statut.get('message')!r}")
    print(f"code d'erreur : {statut.get('code_erreur')!r}")

    print()
    print(f"question de relance (API) : {relance.get('question')!r}")
    print(f"source : {relance.get('source')!r}")
    return 0 if conforme else 1


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
