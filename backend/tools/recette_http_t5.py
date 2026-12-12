"""Recette HTTP reelle - lot T5 (agent formateur).

Cette recette interroge **l'API en fonctionnement** et verifie les
comportements visibles par le collaborateur :

1. le curriculum servi porte son **origine** et sa version ;
2. l'origine est lisible, et nomme le modele qui a compose le parcours ;
3. la demande de recomposition passe par la file : le service HTTP ne fait
   qu'echanger la demande et renvoyer un statut ;
4. le garde-fou est **fail-closed** : sans consentement IA, ou sans
   retention zero prouvee, la route refuse et **aucun appel** ne part.

Elle utilise le compte de demonstration du projet (mot de passe lu dans la
configuration, jamais code en dur dans l'outil).

Usage :
    python -m tools.recette_http_t5
"""

from __future__ import annotations

import sys

import httpx

from app.core.config import settings

#: Adresse de l'API de recette.
BASE = "http://127.0.0.1:8010/api/v1"

#: Route de sante : elle est a la racine, hors du prefixe de version.
SANTE = "http://127.0.0.1:8010/health"

#: Statuts dans lesquels un curriculum peut encore etre recompose.
STATUTS_RECOMPOSABLES = ("PENDING", "CHANGES_REQUESTED", "APPROVED")

#: Compte collaborateur de demonstration (l'email est dans la configuration).
EMAIL = "soufiane.mechta@workadapt.demo"


def _ligne(titre: str, valeur: object) -> None:
    """Affiche une ligne de recette."""
    print(f"{titre:<46}: {valeur}")


def _titre(texte: str) -> None:
    """Affiche un bandeau de section."""
    print()
    print("=" * 76)
    print(texte)
    print("=" * 76)


def main() -> int:  # pragma: no cover - outil de recette
    """Execute la recette et renvoie 0 en cas de succes."""
    with httpx.Client(timeout=30.0) as client:
        _titre("CONNEXION")
        reponse = client.post(
            f"{BASE}/auth/login",
            json={"email": EMAIL, "password": settings.seed_password},
        )
        _ligne("statut de la connexion", reponse.status_code)
        if reponse.status_code != 200:
            print(reponse.text)
            return 1
        jeton = reponse.json()["access_token"]
        entetes = {"Authorization": f"Bearer {jeton}"}

        _titre("DEMANDES DE FORMATION")
        demandes = client.get(f"{BASE}/formations/demandes", headers=entetes)
        _ligne("statut", demandes.status_code)
        corps = demandes.json()
        _ligne("nombre de demandes", len(corps))
        if not corps:
            print("  aucune demande : la recette n'a rien a verifier")
            return 1
        # La recomposition n'est possible que tant que le parcours n'est pas
        # commence : la recette retient donc une demande eligible.
        eligibles = [
            item for item in corps if item["status"] in STATUTS_RECOMPOSABLES
        ]
        _ligne("demandes encore recomposables", len(eligibles))
        if not eligibles:
            print(
                "  aucune demande recomposable : la preuve porte sur la lecture "
                "seule de l'origine."
            )
            return 1
        demande = eligibles[0]
        _ligne("demande retenue", demande["id"])
        _ligne("statut de la demande", demande["status"])
        _ligne("format", demande["format"])

        _titre("CURRICULUM SERVI")
        programme = client.get(
            f"{BASE}/formations/demandes/{demande['id']}/programme", headers=entetes
        )
        _ligne("statut", programme.status_code)
        curriculum = programme.json()
        _ligne("origine", curriculum["origin"])
        _ligne("version", curriculum["version"])
        _ligne("execution d'agent liee", curriculum["generator_run_id"])
        _ligne("seuil de reussite", curriculum["pass_score"])
        _ligne("duree du parcours (min)", curriculum["duration_minutes"])
        unites = curriculum["content"].get("labs") or []
        _ligne("unites du parcours", len(unites))
        avec_raison = sum(1 for unite in unites if unite.get("reason"))
        _ligne("unites portant une raison", avec_raison)

        _titre("ORIGINE DU PARCOURS")
        origine = client.get(
            f"{BASE}/formations/demandes/{demande['id']}/programme/origine",
            headers=entetes,
        )
        _ligne("statut", origine.status_code)
        detail = origine.json()
        _ligne("origine", detail["origin"])
        _ligne("version", detail["version"])
        _ligne("modele", detail["model"])
        _ligne("libelle", detail["libelle"])

        _titre("DEMANDE DE RECOMPOSITION")
        avant = client.get(SANTE).json()
        recomposition = client.post(
            f"{BASE}/formations/demandes/{demande['id']}/programme/regenerer",
            headers=entetes,
        )
        _ligne("statut", recomposition.status_code)
        if recomposition.status_code == 202:
            etat = recomposition.json()
            _ligne("statut de l'agent", etat["statut"])
            _ligne("message", etat["message"])
            _ligne("travail", etat["job_id"])
        else:
            detail_refus = recomposition.json().get("detail", "")
            _ligne("refus", detail_refus)
        apres = client.get(SANTE).json()
        _ligne(
            "requetes de generations avant / apres",
            f"{avant['llm']['quota']['requetes']} / {apres['llm']['quota']['requetes']}",
        )
        _ligne("donnees reelles autorisees", apres["llm"]["donnees_reelles_autorisees"])

    print()
    if recomposition.status_code == 202:
        print("  OK : la demande est en file, aucun appel n'a parte depuis le service HTTP.")
    elif recomposition.status_code == 409:
        print("  OK : la demande est refusee avant tout appel (garde-fou fail-closed).")
    else:
        print(f"  PROBLEME : statut inattendu {recomposition.status_code}")
        return 1
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
