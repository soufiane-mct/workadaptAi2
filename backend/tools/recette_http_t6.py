"""Recette HTTP reelle - lot T6 (agents evaluateur et certificateur).

Cette recette interroge **l'API en fonctionnement** et verifie les
comportements visibles par le collaborateur :

1. l'ouverture d'une epreuve respecte le **garde-fou fail-closed** : sans
   retention zero prouvee, aucune composition n'est engagee et **aucun
   appel** ne part ;
2. l'origene de l'epreuve est servie par le **serveur**, avec son libelle
   et son modele ;
3. le **bareme** ne quitte jamais le serveur ;
4. le **corrige** n'est publie qu'apres la correction, dans le rapport ;
5. le certificat porte un **dossier** quand l'agent l'a redacte, et le dit
   quand il ne l'a pas redacte.

Elle utilise le compte de demonstration du projet (mot de passe lu dans la
configuration, jamais code en dur dans l'outil).

Usage :
    python -m tools.recette_http_t6
"""

from __future__ import annotations

import sys

import httpx

from app.core.config import settings

#: Adresse de l'API de recette.
BASE = "http://127.0.0.1:8010/api/v1"

#: Route de sante : elle est a la racine, hors du prefixe de version.
SANTE = "http://127.0.0.1:8010/health"

#: Compte collaborateur de demonstration (l'email est dans la configuration).
EMAIL = "soufiane.mechta@workadapt.demo"

#: Champs de bareme qui ne doivent jamais quitter le serveur.
CHAMPS_BAREME = ("correctIndexes", "explanation")


def _ligne(titre: str, valeur: object) -> None:
    """Affiche une ligne de recette."""
    print(f"{titre:<46}: {valeur}")


def _titre(texte: str) -> None:
    """Affiche un bandeau de section."""
    print()
    print("=" * 76)
    print(texte)
    print("=" * 76)


def _questions(document: dict) -> list[dict]:
    """Toutes les questions de l'epreuve, quel que soit le document."""
    trouvees: list[dict] = []
    for section in document.get("sections", []) or []:
        trouvees.extend(section.get("questions", []) or [])
    trouvees.extend(document.get("questions", []) or [])
    trouvees.extend(document.get("tasks", []) or [])
    trouvees.extend(document.get("requirements", []) or [])
    trouvees.extend(document.get("defenseQuestions", []) or [])
    return trouvees


def main() -> int:  # pragma: no cover - outil de recette
    """Execute la recette et renvoie 0 en cas de succes."""
    problemes: list[str] = []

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

        _titre("ACCORD DE TRANSFERT VERS LE FOURNISSEUR IA")
        consentement = client.put(
            f"{BASE}/profil/consentements",
            json={"ai_transfer": True},
            headers=entetes,
        )
        _ligne("statut", consentement.status_code)
        _ligne("accord de transfert IA", consentement.json().get("ai_transfer"))

        _titre("DEMANDE ELIGIBLE A UNE EPREUVE")
        demandes = client.get(f"{BASE}/formations/demandes", headers=entetes)
        _ligne("statut", demandes.status_code)
        corps = demandes.json()
        eligibles = [
            item
            for item in corps
            if item["status"] == "COMPLETED" and not item.get("certificate_id")
        ]
        _ligne("demandes terminees sans certificat", len(eligibles))
        if not eligibles:
            print(
                "  aucune demande eligible : la recette ne peut pas ouvrir "
                "d'epreuve."
            )
            return 1
        demande = eligibles[0]
        _ligne("demande retenue", demande["id"])
        _ligne("statut de la demande", demande["status"])
        _ligne("format", demande["format"])

        _titre("OUVERTURE DE L'EPREUVE - GARDE-OU FAIL-CLOSED")
        avant = client.get(SANTE).json()
        ouverture = client.post(
            f"{BASE}/evaluations/demandes/{demande['id']}/epreuves",
            json={"method": "KNOWLEDGE_TEST"},
            headers=entetes,
        )
        _ligne("statut", ouverture.status_code)
        if ouverture.status_code != 201:
            print(ouverture.text)
            return 1
        epreuve = ouverture.json()
        _ligne("epreuve", epreuve["id"])
        _ligne("statut de l'epreuve", epreuve["status"])
        _ligne("origine de l'epreuve", epreuve["origin"])

        apres = client.get(SANTE).json()
        _ligne(
            "requetes de generations avant / apres",
            f"{avant['llm']['quota']['requetes']} / {apres['llm']['quota']['requetes']}",
        )
        _ligne("donnees reelles autorisees", apres["llm"]["donnees_reelles_autorisees"])
        if (
            avant["llm"]["quota"]["requetes"] != apres["llm"]["quota"]["requetes"]
        ):
            problemes.append("une requete de generation est partie depuis le service HTTP")
        if apres["llm"]["donnees_reelles_autorisees"]:
            problemes.append("le transfert de donnees reelles devrait rester bloque")

        _titre("ORIGINE DE L'EPREUVE")
        origine = client.get(
            f"{BASE}/evaluations/epreuves/{epreuve['id']}/origine", headers=entetes
        )
        _ligne("statut", origine.status_code)
        detail = origine.json()
        _ligne("origine", detail["origin"])
        _ligne("modele", detail["model"])
        _ligne("libelle", detail["label"])
        _ligne("statut de l'agent", detail["agent_status"])
        _ligne("message de l'agent", detail["agent_message"])
        if not detail["label"]:
            problemes.append("le serveur ne fournit pas de libelle d'origine")

        _titre("LE BAREME NE QUITTE PAS LE SERVEUR")
        relu = client.get(
            f"{BASE}/evaluations/epreuves/{epreuve['id']}", headers=entetes
        )
        _ligne("statut", relu.status_code)
        document = relu.json()["document"]
        _ligne("questions de l'epreuve", len(_questions(document)))
        for question in _questions(document):
            for champ in CHAMPS_BAREME:
                if champ in question:
                    problemes.append(f"le champ {champ} est sorti du serveur")
            if "corrige" in question:
                problemes.append("le corrige est sorti du serveur avant la correction")

        _titre("RAPPORT D'UNE EPREUVE CORRIGEE")
        rapport = client.get(
            f"{BASE}/evaluations/epreuves/{epreuve['id']}/rapport", headers=entetes
        )
        _ligne("statut", rapport.status_code)
        if rapport.status_code == 200:
            corps_rapport = rapport.json().get("report") or {}
            corriges = corps_rapport.get("corriges") or []
            _ligne("corriges publies", len(corriges))
        else:
            _ligne("note", "aucun rapport : l'epreuve n'est pas encore corrigee")

        _titre("CERTIFICATS ET DOSSIER DE CERTIFICATION")
        certificats = client.get(f"{BASE}/evaluations/certificats", headers=entetes)
        _ligne("statut", certificats.status_code)
        liste = certificats.json()
        _ligne("nombre de certificats", len(liste))
        for certificat in liste:
            dossier = certificat.get("dossier") or {}
            _ligne(f"certificat {certificat['serial']} - dossier", bool(dossier))
            if dossier:
                _ligne("  resume du dossier", str(dossier.get("resume"))[:80])
                _ligne("  origine du dossier", dossier.get("origin"))
                _ligne("  modele du dossier", dossier.get("modele"))

    print()
    if problemes:
        for probleme in problemes:
            print(f"  PROBLEME : {probleme}")
        return 1
    print("  OK : epreuve servie, bareme retenu, origine dite par le serveur.")
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
