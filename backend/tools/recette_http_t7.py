"""Recette HTTP reelle - lot T7 (agent « analyste » et inference d'ecart).

Cette recette interroge **l'API en fonctionnement** et verifie les
comportements visibles par le RH et par le collaborateur :

1. l'analyse quotidienne se **declenche** depuis le compte RH, et le compte
   rendu dit ce qui a ete examine, ce qui etait deja a jour, et ce qui a ete
   depose ;
2. elle est **refusee** a un collaborateur : l'analyse est une decision
   d'entreprise, pas une action individuelle ;
3. le service HTTP ne fait **jamais** d'appel au fournisseur : il depose un
   travail dans la file, et c'est le worker qui le traite ;
4. tant que la retention zero n'est pas prouvee, l'analyse de donnees
   reelles est **bloquee**, et le compte rendu le dit explicitement ;
5. l'origine de l'inference d'un ecart est **decidee par le serveur** et
   exposee dans l'API : l'interface ne la devine pas ;
6. une inference de regles du serveur **le dit** dans son texte : rien n'est
   presente comme produit par une IA.

Elle utilise les comptes de demonstration du projet (mot de passe lu dans la
configuration, jamais code en dur dans l'outil).

Usage :
    python -m tools.recette_http_t7
"""

from __future__ import annotations

import sys

import httpx

from app.core.config import settings

#: Adresse de l'API de recette.
BASE = "http://127.0.0.1:8010/api/v1"

#: Route de sante : elle est a la racine, hors du prefixe de version.
SANTE = "http://127.0.0.1:8010/health"

#: Compte RH de demonstration.
EMAIL_RH = "kawtar.souiyah@workadapt.demo"

#: Compte administrateur de demonstration.
EMAIL_ADMIN = "yassine.berrada@workadapt.demo"

#: Compte collaborateur de demonstration : il ne doit pas declencher
#: l'analyse quotidienne.
EMAIL_COLLABORATEUR = "soufiane.mechta@workadapt.demo"

#: Marqueur qui annonce une inference produite par les regles du serveur.
MARQUEUR_REGLES = "Règle serveur"


def _ligne(titre: str, valeur: object) -> None:
    """Affiche une ligne de recette."""
    print(f"{titre:<46}: {valeur}")


def _titre(texte: str) -> None:
    """Affiche un bandeau de section."""
    print()
    print("=" * 76)
    print(texte)
    print("=" * 76)


def _connexion(client: httpx.Client, email: str) -> tuple[str | None, str]:
    """Connecte un compte de demonstration et renvoie (jeton, message)."""
    reponse = client.post(
        f"{BASE}/auth/login",
        json={"email": email, "password": settings.seed_password},
    )
    if reponse.status_code != 200:
        return None, f"connexion refusée ({reponse.status_code}) : {reponse.text[:120]}"
    return reponse.json()["access_token"], "connecté"


def main() -> int:  # pragma: no cover - outil de recette
    """Execute la recette et renvoie 0 en cas de succes."""
    problemes: list[str] = []

    with httpx.Client(timeout=30.0) as client:
        _titre("CONNEXIONS")
        jeton_rh, message_rh = _connexion(client, EMAIL_RH)
        _ligne(f"compte RH ({EMAIL_RH})", message_rh)
        jeton_admin, message_admin = _connexion(client, EMAIL_ADMIN)
        _ligne(f"compte administrateur ({EMAIL_ADMIN})", message_admin)
        jeton_collaborateur, message_collaborateur = _connexion(
            client, EMAIL_COLLABORATEUR
        )
        _ligne(f"compte collaborateur ({EMAIL_COLLABORATEUR})", message_collaborateur)
        if not jeton_rh or not jeton_admin or not jeton_collaborateur:
            for probleme in ("connexion impossible pour au moins un compte",):
                problemes.append(probleme)
            return 1
        entetes_rh = {"Authorization": f"Bearer {jeton_rh}"}
        entetes_admin = {"Authorization": f"Bearer {jeton_admin}"}
        entetes_collaborateur = {"Authorization": f"Bearer {jeton_collaborateur}"}

        _titre("ANALYSE QUOTIDIENNE - DECLENCHEMENT PAR LE RH")
        avant = client.get(SANTE).json()
        reponse = client.post(
            f"{BASE}/rh/analyse-quotidienne",
            headers=entetes_rh,
        )
        _ligne("statut", reponse.status_code)
        if reponse.status_code != 200:
            print(reponse.text)
            return 1
        compte = reponse.json()
        for cle in (
            "ecarts_examines",
            "ecarts_en_cache",
            "ecarts_a_analyser",
            "lots",
            "collaborateurs_ecartes",
        ):
            _ligne(cle, compte.get(cle))
        _ligne("bloque", compte.get("bloque"))
        _ligne("message", compte.get("message"))
        _ligne("travaux déposés", len(compte.get("jobs") or []))
        if not compte.get("message"):
            problemes.append("le compte rendu ne dit pas ce qu'il a fait")
        if compte.get("bloque") != "DONNEES_REELLES_BLOQUEES":
            problemes.append(
                "le blocage des données réelles n'est pas signalé : la "
                "rétention zéro n'est pourtant pas prouvée"
            )
        if compte.get("lots"):
            problemes.append(
                "des lots ont été déposés alors que les données réelles sont "
                "bloquées"
            )

        _titre("ANALYSE QUOTIDIENNE - ADMINISTRATEUR ET COLLABORATEUR")
        administration = client.post(
            f"{BASE}/rh/analyse-quotidienne",
            headers=entetes_admin,
        )
        _ligne("statut (administrateur)", administration.status_code)
        if administration.status_code != 200:
            problemes.append("l'administrateur ne peut pas déclencher l'analyse")
        refus = client.post(
            f"{BASE}/rh/analyse-quotidienne",
            headers=entetes_collaborateur,
        )
        _ligne("statut (collaborateur)", refus.status_code)
        if refus.status_code not in (401, 403):
            problemes.append(
                "un collaborateur a pu déclencher l'analyse quotidienne : "
                f"statut {refus.status_code}"
            )

        _titre("AUCUN APPEL AU FOURNISSEUR DEPUIS LE SERVICE HTTP")
        apres = client.get(SANTE).json()
        _ligne(
            "requêtes de générations avant / après",
            f"{avant['llm']['quota']['requetes']} / {apres['llm']['quota']['requetes']}",
        )
        _ligne("données réelles autorisées", apres["llm"]["donnees_reelles_autorisees"])
        if avant["llm"]["quota"]["requetes"] != apres["llm"]["quota"]["requetes"]:
            problemes.append("une requête de génération est partie depuis le service HTTP")
        if apres["llm"]["donnees_reelles_autorisees"]:
            problemes.append("le transfert de données réelles devrait rester bloqué")

        _titre("ORIGINE DE L'INFERENCE - DECIDEE PAR LE SERVEUR")
        ecarts = client.get(f"{BASE}/profil/ecarts", headers=entetes_collaborateur)
        _ligne("statut", ecarts.status_code)
        if ecarts.status_code != 200:
            print(ecarts.text)
            return 1
        liste = ecarts.json()
        _ligne("écarts servis", len(liste))
        origines: set[str] = set()
        for ecart in liste:
            origine = ecart.get("inference_origin")
            origines.add(str(origine))
            _ligne(
                f"écart {ecart.get('skill_code')} - origine",
                f"{origine} / modèle {ecart.get('inference_model')} / "
                f"faits cités {len(ecart.get('inference_sources') or [])}",
            )
            if origine not in ("DETERMINISTE", "AGENT"):
                problemes.append(f"origine d'inférence inattendue : {origine}")
            if origine == "AGENT" and not ecart.get("inference_model"):
                problemes.append(
                    "une inférence d'agent ne porte pas le modèle réellement utilisé"
                )
            if origine == "DETERMINISTE" and not str(
                ecart.get("inference") or ""
            ).startswith(MARQUEUR_REGLES):
                problemes.append(
                    "une inférence de règles du serveur ne dit pas qu'elle en est une"
                )
        _ligne("origines rencontrées", sorted(origines))

        _titre("LE TEXTE NE LAIT PAS CROIRE A UNE PRODUCTION D'IA")
        for ecart in liste:
            if ecart.get("inference_origin") != "DETERMINISTE":
                continue
            texte = str(ecart.get("inference") or "")
            if MARQUEUR_REGLES not in texte:
                problemes.append(
                    f"l'écart {ecart.get('skill_code')} ne dit pas que son "
                    "inférence vient des règles du serveur"
                )
            else:
                print(f"  « {texte[:110]}… »")

    print()
    if problemes:
        for probleme in problemes:
            print(f"  PROBLEME : {probleme}")
        return 1
    print("  OK : analyse quotidienne servie par le serveur, origine de l'inférence "
          "exposée, aucun appel depuis le service HTTP.")
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
