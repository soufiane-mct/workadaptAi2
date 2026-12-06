"""Recette d'intégration du collecteur local vers l'API WorkAdapt.

Le script exerce le chemin réel du poste émetteur : enregistrement du poste,
délivrance du jeton de synchronisation, dépôt d'un lot de relevés réellement
produits par le collecteur, rejeu du même lot, refus des mauvais jetons,
révocation du jeton au retrait du consentement et refus sans consentement.

La recette ne suppose que la bibliothèque standard : aucune dépendance
supplémentaire n'est nécessaire pour la lancer. Elle n'écrit rien dans le
dépôt.

Configuration (variables d'environnement) :

- ``WORKADAPT_API_URL`` : adresse de l'API, ``http://127.0.0.1:8010/api/v1``
  par défaut ;
- ``WORKADAPT_DEMO_EMAIL`` : compte collaborateur du jeu de démonstration ;
- ``WORKADAPT_ADMIN_EMAIL`` : compte administrateur racine de la plateforme ;
- ``WORKADAPT_SEED_PASSWORD`` : mot de passe commun des comptes de
  démonstration.
"""

from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

BASE = os.environ.get("WORKADAPT_API_URL", "http://127.0.0.1:8010/api/v1").rstrip("/")
DEMO_EMAIL = os.environ.get("WORKADAPT_DEMO_EMAIL", "soufiane.mechta@workadapt.demo")
ADMIN_EMAIL = os.environ.get("WORKADAPT_ADMIN_EMAIL", "yassine.berrada@workadapt.demo")
MOT_DE_PASSE = os.environ.get("WORKADAPT_SEED_PASSWORD", "Demo2026!")

FIXTURE = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "workadapt_events_v3.jsonl"

ok = 0
ko = 0


def signaler_echec(message: str, titre: str = "Recette collecteur") -> None:
    """Signale un échec à la plateforme d'intégration continue.

    La commande de workflow `::error::` produit une annotation attachée au
    job : elle reste lisible dans l'interface et dans l'API publique du
    dépôt, alors que le journal détaillé du job exige des droits
    d'administration. Sans elle, un échec en intégration continue ne dit rien
    de sa cause.
    """
    texte = str(message)
    for caractere, remplacement in (("%", "%25"), ("\r", "%0D"), ("\n", "%0A"), ("::", "%3A%3A")):
        texte = texte.replace(caractere, remplacement)
    print(f"::error title={titre}::{texte}")


def etape(titre: str, condition: bool, detail: str = "") -> None:
    """Affiche le résultat d'un contrôle et tient le décompte."""
    global ok, ko
    if condition:
        ok += 1
        print(f"OK   {titre}" + (f" — {detail}" if detail else ""))
    else:
        ko += 1
        print(f"ECHEC {titre}" + (f" — {detail}" if detail else ""))
        signaler_echec(f"{titre} — {detail}" if detail else titre)


def appel(
    methode: str,
    chemin: str,
    corps: dict | None = None,
    jeton: str | None = None,
) -> tuple[int, object]:
    """Exécute un appel HTTP et renvoie le statut avec le corps décodé."""
    donnees = json.dumps(corps).encode("utf-8") if corps is not None else None
    requete = urllib.request.Request(f"{BASE}{chemin}", data=donnees, method=methode)
    requete.add_header("Content-Type", "application/json")
    if jeton:
        requete.add_header("Authorization", f"Bearer {jeton}")
    try:
        with urllib.request.urlopen(requete, timeout=30) as reponse:
            brut = reponse.read()
            return reponse.status, (json.loads(brut) if brut else None)
    except urllib.error.HTTPError as erreur:
        brut = erreur.read()
        try:
            return erreur.code, json.loads(brut) if brut else None
        except json.JSONDecodeError:
            return erreur.code, brut.decode("utf-8", "replace")


def connexion(email: str, mot_de_passe: str) -> tuple[int, dict]:
    """Ouvre une session et renvoie le statut et la paire de jetons."""
    statut, corps = appel("POST", "/auth/login", {"email": email, "password": mot_de_passe})
    if statut != 200 or not isinstance(corps, dict):
        return statut, {}
    return statut, corps


def lire_releves() -> list[dict]:
    """Relit la fixture de relevés réellement produits par le collecteur."""
    if not FIXTURE.exists():
        return []
    releves = []
    for ligne in FIXTURE.read_text(encoding="utf-8").splitlines():
        if ligne.strip():
            releves.append(json.loads(ligne))
    return releves


def lot(releves: list[dict]) -> dict:
    """Lot transmis à l'API, au format que le collecteur produit."""
    return {"schema_version": 3, "events": releves}


def second_collaborateur() -> tuple[str | None, str | None]:
    """Inscrit puis fait valider un second collaborateur.

    Renvoie son jeton d'accès et son identifiant de compte. Le rôle demandé
    reste en attente : c'est l'administrateur qui le valide, comme pour toute
    inscription.
    """
    suffixe = str(int(time.time()))
    email = f"poste.recette.{suffixe}@workadapt.demo"
    statut, corps = appel(
        "POST",
        "/auth/register",
        {
            "email": email,
            "password": "MotDePasseRecette2026!",
            "first_name": "Poste",
            "last_name": "Recette",
            "role": "EMPLOYEE",
            "department": "Ingénierie",
            "job_title": "Développeuse",
        },
    )
    if statut != 201 or not isinstance(corps, dict):
        return None, None

    _statut, paire_admin = connexion(ADMIN_EMAIL, MOT_DE_PASSE)
    jeton_admin = paire_admin.get("access_token") if paire_admin else None
    if not jeton_admin:
        return None, None

    _statut, en_attente = appel("GET", "/admin/comptes/en-attente", jeton=jeton_admin)
    identifiant = None
    if isinstance(en_attente, dict):
        for compte in en_attente.get("accounts", []):
            if isinstance(compte, dict) and compte.get("email") == email:
                identifiant = compte.get("id")
                break
    if not identifiant:
        return None, None

    statut, _corps = appel(
        "POST",
        f"/admin/comptes/{identifiant}/valider-role",
        {},
        jeton=jeton_admin,
    )
    if statut != 200:
        return None, None

    _statut, paire = connexion(email, "MotDePasseRecette2026!")
    jeton = paire.get("access_token") if paire else None
    return jeton, str(identifiant)


def principal() -> int:
    releves = lire_releves()
    etape(
        "La fixture de relevés réels du collecteur est lisible",
        len(releves) == 8,
        f"{len(releves)} relevé(s)",
    )
    if not releves:
        return 1

    poste = str(releves[0].get("device_id") or "")
    etape(
        "Les relevés déclarent tous le même poste",
        bool(poste) and all(str(releve.get("device_id")) == poste for releve in releves),
        poste,
    )

    # --- Session du collaborateur ------------------------------------------
    statut, paire = connexion(DEMO_EMAIL, MOT_DE_PASSE)
    jeton_session = paire.get("access_token") if paire else None
    etape(
        "Session du collaborateur ouverte",
        statut == 200 and bool(jeton_session),
        f"statut {statut}",
    )
    if not jeton_session:
        return 1

    statut, consentements = appel("GET", "/profil/consentements", jeton=jeton_session)
    etape(
        "Le consentement de collecte est actif",
        statut == 200 and isinstance(consentements, dict) and consentements.get("collect") is True,
        f"statut {statut}",
    )

    # --- Enregistrement du poste ------------------------------------------
    statut, appareil = appel(
        "POST",
        "/collecte/appareils",
        {"device_id": poste, "label": "Poste de recette", "platform": "windows"},
        jeton=jeton_session,
    )
    jeton_poste = ""
    if isinstance(appareil, dict):
        jeton_poste = str(appareil.get("sync_token") or "")
    etape(
        "Le poste est enregistré et reçoit son jeton de synchronisation",
        statut == 201 and bool(jeton_poste),
        f"statut {statut}",
    )
    if not jeton_poste:
        return 1

    # --- Ingestion du lot ---------------------------------------------------
    statut, rapport = appel("POST", "/collecte/evenements", lot(releves), jeton=jeton_poste)
    rapport = rapport if isinstance(rapport, dict) else {}
    etape(
        "Le lot de relevés est ingéré par le jeton du poste",
        statut == 200
        and rapport.get("received") == len(releves)
        and rapport.get("accepted") == len(releves)
        and rapport.get("rejected") == 0,
        f"statut {statut}, reçu {rapport.get('received')}, "
        f"accepté {rapport.get('accepted')}, rejeté {rapport.get('rejected')}",
    )

    statut, observations = appel(
        "GET",
        "/collecte/evenements?jours=365",
        jeton=jeton_session,
    )
    collecteur = 0
    if isinstance(observations, list):
        collecteur = len(
            [
                observation
                for observation in observations
                if isinstance(observation, dict) and observation.get("source") == "COLLECTOR"
            ]
        )
    etape(
        "Le fil des observations contient les relevés ingérés",
        statut == 200 and collecteur >= len(releves),
        f"{collecteur} observation(s) de source COLLECTOR",
    )

    # --- Déduplication ------------------------------------------------------
    statut, rapport = appel("POST", "/collecte/evenements", lot(releves), jeton=jeton_poste)
    rapport = rapport if isinstance(rapport, dict) else {}
    etape(
        "Le rejeu du même lot ne crée rien de nouveau",
        statut == 200
        and rapport.get("accepted") == 0
        and rapport.get("duplicates") == len(releves),
        f"accepté {rapport.get('accepted')}, doublon {rapport.get('duplicates')}",
    )

    # --- Mauvais jetons -----------------------------------------------------
    statut, _corps = appel(
        "POST",
        "/collecte/evenements",
        lot(releves[:1]),
        jeton=jeton_session,
    )
    etape(
        "Un jeton de session ne permet pas d'ingérer",
        statut == 401,
        f"statut {statut}",
    )

    statut, _corps = appel(
        "POST",
        "/collecte/evenements",
        lot(releves[:1]),
        jeton="jeton-inexistant",
    )
    etape(
        "Un jeton de poste inconnu est refusé",
        statut == 401,
        f"statut {statut}",
    )

    # --- Consentement retiré -----------------------------------------------
    # Le retrait du consentement est immédiat : les jetons des postes sont
    # révoqués. Le poste ne peut donc plus émettre du tout.
    statut, _corps = appel(
        "PUT",
        "/profil/consentements",
        {"collect": False, "reason": "Recette d'intégration : contrôle du refus"},
        jeton=jeton_session,
    )
    etape(
        "Le consentement de collecte peut être suspendu",
        statut == 200,
        f"statut {statut}",
    )

    statut, _corps = appel(
        "POST",
        "/collecte/evenements",
        lot(releves[:1]),
        jeton=jeton_poste,
    )
    etape(
        "Le retrait du consentement révoque le jeton du poste",
        statut == 401,
        f"statut {statut}",
    )

    # Le garde-fou du serveur reste actif : un poste ré-enregistré pendant la
    # suspension est refusé, même avec un jeton valide.
    statut, corps = appel(
        "POST",
        "/collecte/appareils",
        {"device_id": poste, "label": "Poste de recette"},
        jeton=jeton_session,
    )
    etape(
        "Le poste peut être ré-enregistré pendant la suspension",
        statut == 201,
        f"statut {statut}",
    )
    jeton_suspendu = corps.get("sync_token", "") if isinstance(corps, dict) else ""
    if jeton_suspendu:
        statut, _corps = appel(
            "POST",
            "/collecte/evenements",
            lot(releves[:1]),
            jeton=jeton_suspendu,
        )
        etape(
            "Sans consentement, aucun relevé n'est enregistré",
            statut == 403,
            f"statut {statut}",
        )
    else:
        etape(
            "Sans consentement, aucun relevé n'est enregistré",
            False,
            "aucun jeton de poste obtenu",
        )

    statut, _corps = appel(
        "PUT",
        "/profil/consentements",
        {"collect": True, "reason": "Recette d'intégration : rétablissement"},
        jeton=jeton_session,
    )
    etape(
        "Le consentement de collecte est rétabli",
        statut == 200,
        f"statut {statut}",
    )

    # L'autorisation d'émettre reste explicite : le poste doit être
    # réenregistré pour obtenir un nouveau jeton.
    statut, appareil = appel(
        "POST",
        "/collecte/appareils",
        {"device_id": poste, "label": "Poste de recette", "platform": "windows"},
        jeton=jeton_session,
    )
    if isinstance(appareil, dict):
        jeton_poste = str(appareil.get("sync_token") or "")
    etape(
        "Le poste est réenregistré et reçoit un nouveau jeton",
        statut == 201 and bool(jeton_poste),
        f"statut {statut}",
    )
    if not jeton_poste:
        return 1

    # --- Relevé déclarant un autre poste -------------------------------------
    etranger = dict(releves[0])
    etranger["event_id"] = "f" * 64
    etranger["device_id"] = "ffffffffffffffff"
    statut, rapport = appel(
        "POST",
        "/collecte/evenements",
        lot([etranger]),
        jeton=jeton_poste,
    )
    rapport = rapport if isinstance(rapport, dict) else {}
    etape(
        "Un relevé déclarant un autre poste est rejeté",
        statut == 200 and rapport.get("accepted") == 0 and rapport.get("rejected") == 1,
        f"accepté {rapport.get('accepted')}, rejeté {rapport.get('rejected')}",
    )

    # --- Cloisonnement des postes --------------------------------------------
    jeton_second, _identifiant = second_collaborateur()
    if jeton_second:
        statut, _corps = appel(
            "POST",
            "/collecte/appareils",
            {"device_id": poste, "label": "Poste concurrent"},
            jeton=jeton_second,
        )
        etape(
            "Un poste déjà rattaché à un autre collaborateur est refusé",
            statut == 409,
            f"statut {statut}",
        )

        # --- Un second collaborateur observe le même contenu ------------------
        # L'identifiant d'un relevé est dérivé de son **contenu** (source,
        # type, instant, application, titre), pas de la personne : deux
        # collaborateurs peuvent observer le même outil. La déduplication est
        # donc **par collaborateur** : le second est servi, ses observations ne
        # sont pas confondues avec celles du premier.
        statut, consentements_second = appel(
            "PUT",
            "/profil/consentements",
            {"collect": True, "share_with_supervisor": False},
            jeton=jeton_second,
        )
        etape(
            "Le second collaborateur accepte la collecte",
            statut == 200 and isinstance(consentements_second, dict),
            f"statut {statut}",
        )

        poste_second = "poste-recette-concurrent"
        statut, appareil_second = appel(
            "POST",
            "/collecte/appareils",
            {"device_id": poste_second, "label": "Poste du second collaborateur"},
            jeton=jeton_second,
        )
        jeton_poste_second = (
            str(appareil_second.get("sync_token") or "")
            if isinstance(appareil_second, dict)
            else ""
        )
        etape(
            "Le second collaborateur enregistre son poste",
            statut == 201 and bool(jeton_poste_second),
            f"statut {statut}",
        )

        if jeton_poste_second:
            releves_second = []
            for releve in releves:
                copie = dict(releve)
                copie["device_id"] = poste_second
                releves_second.append(copie)
            statut, rapport_second = appel(
                "POST",
                "/collecte/evenements",
                lot(releves_second),
                jeton=jeton_poste_second,
            )
            rapport_second = rapport_second if isinstance(rapport_second, dict) else {}
            etape(
                "Le second collaborateur ingère le même lot sans doublon",
                statut == 200
                and rapport_second.get("accepted") == len(releves)
                and rapport_second.get("duplicates") == 0,
                f"accepté {rapport_second.get('accepted')}, "
                f"doublon {rapport_second.get('duplicates')}",
            )

            statut, observations_second = appel(
                "GET",
                "/collecte/evenements?jours=365",
                jeton=jeton_second,
            )
            etape(
                "Le second collaborateur retrouve ses propres observations",
                statut == 200
                and isinstance(observations_second, list)
                and len(observations_second) >= 1,
                f"{len(observations_second)} observation(s)"
                if isinstance(observations_second, list)
                else "",
            )
        else:
            etape(
                "Le second collaborateur ingère le même lot sans doublon",
                False,
                "aucun jeton de poste obtenu",
            )
    else:
        etape(
            "Un poste déjà rattaché à un autre collaborateur est refusé",
            False,
            "le second collaborateur n'a pas pu être validé",
        )

    # --- État du poste et de l'exécution -------------------------------------
    statut, appareils = appel("GET", "/collecte/appareils", jeton=jeton_session)
    liste = appareils if isinstance(appareils, list) else []
    etape(
        "Le poste figure parmi les appareils autorisés",
        statut == 200
        and any(
            isinstance(appareil, dict) and appareil.get("device_id") == poste for appareil in liste
        ),
        f"{len(liste)} poste(s)",
    )

    statut, executions = appel("GET", "/collecte/executions", jeton=jeton_session)
    ingeree = 0
    if isinstance(executions, list):
        ingeree = len(
            [
                execution
                for execution in executions
                if isinstance(execution, dict) and execution.get("events_count") == len(releves)
            ]
        )
    etape(
        "L'exécution de collecte porte les compteurs attendus",
        statut == 200 and ingeree >= 1,
        f"{ingeree} exécution(s) de {len(releves)} relevé(s)",
    )

    print()
    print(f"RECETTE COLLECTEUR : {ok} contrôle(s) réussi(s), {ko} échec(s).")
    return 1 if ko else 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        # La console Windows utilise un encodage local : les accents du
        # rapport doivent rester lisibles.
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(principal())
