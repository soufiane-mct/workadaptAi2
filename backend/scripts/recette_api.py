"""Recette d'intégration de l'API WorkAdapt.

Le script exerce l'API telle que l'interface la consomme : inscription,
connexion, rotation de session, espace du collaborateur, création d'une
demande de formation, dépôt des preuves, clôture du parcours, ouverture d'une
épreuve après la formation, puis espaces par rôle.

Il n'écrit rien dans le dépôt et n'utilise que la bibliothèque standard :
aucune dépendance supplémentaire n'est nécessaire pour le lancer.

Configuration (variables d'environnement) :

- ``WORKADAPT_API_URL`` : adresse de l'API, ``http://127.0.0.1:8010/api/v1``
  par défaut ;
- ``WORKADAPT_DEMO_EMAIL`` : compte collaborateur du jeu de démonstration ;
- ``WORKADAPT_MANAGER_EMAIL`` : compte encadrant du jeu de démonstration ;
- ``WORKADAPT_RH_EMAIL`` : compte ressources humaines du jeu de démonstration ;
- ``WORKADAPT_ADMIN_EMAIL`` : compte administrateur racine de la plateforme ;
- ``WORKADAPT_SEED_PASSWORD`` : mot de passe commun des comptes de démonstration.
"""

from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.request

BASE = os.environ.get("WORKADAPT_API_URL", "http://127.0.0.1:8010/api/v1").rstrip("/")
DEMO_EMAIL = os.environ.get("WORKADAPT_DEMO_EMAIL", "soufiane.mechta@workadapt.demo")
MANAGER_EMAIL = os.environ.get("WORKADAPT_MANAGER_EMAIL", "ahmed.elfellah@workadapt.demo")
RH_EMAIL = os.environ.get("WORKADAPT_RH_EMAIL", "kawtar.souiyah@workadapt.demo")
ADMIN_EMAIL = os.environ.get("WORKADAPT_ADMIN_EMAIL", "yassine.berrada@workadapt.demo")
DEMO_PASSWORD = os.environ.get("WORKADAPT_SEED_PASSWORD", "Demo2026!")

# L'inscription est vérifiée à chaque exécution : une adresse unique évite de
# buter sur le compte déjà créé par une recette précédente.
SUFFIXE = str(int(time.time()))

ok = 0
ko = 0


def signaler_echec(message: str, titre: str = "Recette API") -> None:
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
    statut, corps = appel(
        "POST",
        "/auth/login",
        {"email": email, "password": mot_de_passe},
    )
    if statut != 200 or not isinstance(corps, dict):
        return statut, {}
    return statut, corps


def unites_du_curriculum(contenu: dict) -> list[dict]:
    """Unités réelles du curriculum, quel que soit le format du parcours."""
    formats = {
        "MULTIMEDIA": ("episodes", "estimatedMinutes"),
        "INTERACTIVE": ("drillSets", "estimatedMinutes"),
        "PRACTICAL": ("labs", "estimatedMinutes"),
        "PROJECT": ("milestones", "estimatedMinutes"),
        "SIMULATION": ("scenarios", "estimatedMinutes"),
        "AI_TUTORED": ("tutorSessions", "estimatedMinutes"),
        "COLLABORATIVE": ("sprints", "estimatedMinutes"),
    }
    couple = formats.get(contenu.get("format", ""))
    if couple is None:
        return []
    cle, minutes = couple
    return [
        {
            "id": unite["id"],
            "title": unite.get("title") or unite.get("topic") or unite["id"],
            "minutes": int(unite.get(minutes) or 30),
        }
        for unite in contenu.get(cle, [])
    ]


def notion_de_l_unite(contenu: dict, unite_id: str) -> str:
    """Notions attendues par une unité, lues dans le curriculum du serveur."""
    format = contenu.get("format")
    if format == "MULTIMEDIA":
        for item in contenu.get("episodes", []):
            if item["id"] == unite_id:
                return " ".join(item.get("keyPoints") or [])
    if format == "INTERACTIVE":
        for item in contenu.get("drillSets", []):
            if item["id"] == unite_id:
                return " ".join(
                    [item.get("notion", "")]
                    + [card.get("back", "") for card in item.get("cards", [])]
                )
    if format == "PRACTICAL":
        for item in contenu.get("labs", []):
            if item["id"] == unite_id:
                return " ".join([*(item.get("successCriteria") or []), *(item.get("steps") or [])])
    if format == "PROJECT":
        for item in contenu.get("milestones", []):
            if item["id"] == unite_id:
                return " ".join([*(item.get("criteria") or []), *(item.get("tasks") or [])])
    if format == "SIMULATION":
        for item in contenu.get("scenarios", []):
            if item["id"] == unite_id:
                decisions = item.get("decisions", [])
                return " ".join(
                    [
                        *(item.get("signals") or []),
                        *[decision.get("prompt", "") for decision in decisions],
                    ]
                )
    if format == "AI_TUTORED":
        for item in contenu.get("tutorSessions", []):
            if item["id"] == unite_id:
                return " ".join(
                    [
                        item.get("objective", ""),
                        *(item.get("exercise", {}).get("expected") or []),
                    ]
                )
    if format == "COLLABORATIVE":
        for item in contenu.get("sprints", []):
            if item["id"] == unite_id:
                return " ".join(
                    [
                        item.get("individualTask", ""),
                        *(item.get("peerReviewCriteria") or []),
                    ]
                )
    return ""


def restitution(notion: str, titre: str) -> str:
    """Restitution écrite : elle relie le travail fait à l'objectif de l'unité."""
    return (
        f"Atelier « {titre} » réalisé en intégralité pendant la session. "
        f"Travail effectué : {notion.strip()}. "
        "Les commandes ont été exécutées dans l'environnement, les sorties ont été "
        "relevées et confrontées aux critères annoncés. Les observations ont été "
        "consignées dans le rapport d'exécution, avec la procédure de reprise en cas "
        "d'écart."
    )


def principal() -> int:
    """Déroule la recette et renvoie le code de sortie."""
    # ------------------------------------------------------------------
    # Santé du service
    # ------------------------------------------------------------------
    statut, _ = appel("GET", "/ping")
    etape("L'API répond", statut == 200, f"statut {statut}")
    if statut != 200:
        return 1

    # ------------------------------------------------------------------
    # Inscription : le compte est créé, mais son rôle reste en attente
    # ------------------------------------------------------------------
    email = f"recette.api.{SUFFIXE}@exemple.test"
    statut, paire = appel(
        "POST",
        "/auth/register",
        {
            "email": email,
            "password": "motdepasse2026",
            "first_name": "Recette",
            "last_name": "Sept",
            "role": "EMPLOYEE",
            "department": "Opérations",
            "job_title": "Analyste",
        },
    )
    etape("Inscription acceptée", statut == 201, f"statut {statut}")
    if statut != 201 or not isinstance(paire, dict):
        return 1
    jeton_inscrit = paire["access_token"]

    statut, compte_inscrit = appel("GET", "/auth/me", jeton=jeton_inscrit)
    etape(
        "Le compte inscrit connaît son rôle et l’état de sa demande",
        statut == 200
        and isinstance(compte_inscrit, dict)
        and compte_inscrit.get("role") == "EMPLOYEE"
        and compte_inscrit.get("role_validated") is False,
    )
    identifiant_inscrit = compte_inscrit.get("id") if isinstance(compte_inscrit, dict) else None

    statut, _ = appel("GET", "/profil/competences", jeton=jeton_inscrit)
    etape("Aucun espace métier avant validation", statut == 403, f"statut {statut}")

    # ------------------------------------------------------------------
    # Approbation administrative : la file est comptée par le serveur
    # ------------------------------------------------------------------
    statut, paire_admin = connexion(ADMIN_EMAIL, DEMO_PASSWORD)
    etape("Connexion de l’administrateur", statut == 200, f"statut {statut}")
    if statut != 200 or not isinstance(paire_admin, dict):
        return 1
    jeton_admin = paire_admin["access_token"]

    statut, file_attente = appel("GET", "/admin/comptes/en-attente", jeton=jeton_admin)
    etape(
        "La file des comptes en attente est comptée par le serveur",
        statut == 200
        and isinstance(file_attente, dict)
        and isinstance(file_attente.get("total"), int)
        and file_attente.get("total", 0) >= 1
        and any(compte.get("email") == email for compte in file_attente.get("accounts", [])),
        f"{file_attente.get('total')} en attente" if isinstance(file_attente, dict) else "",
    )

    # ------------------------------------------------------------------
    # Validation : le rôle demandé devient utilisable
    # ------------------------------------------------------------------
    statut, validation = appel(
        "POST",
        f"/admin/comptes/{identifiant_inscrit}/valider-role",
        jeton=jeton_admin,
    )
    etape(
        "L’administrateur valide le rôle demandé",
        statut == 200 and isinstance(validation, dict) and validation.get("role_validated") is True,
        f"statut {statut}",
    )

    statut, _ = appel("GET", "/profil/competences", jeton=jeton_inscrit)
    etape("L’espace métier s’ouvre après validation", statut == 200, f"statut {statut}")

    statut, compte_admin = appel("GET", "/auth/me", jeton=jeton_admin)
    identifiant_admin = compte_admin.get("id") if isinstance(compte_admin, dict) else None
    statut, _ = appel(
        "POST",
        f"/admin/comptes/{identifiant_admin}/valider-role",
        jeton=jeton_admin,
    )
    etape("L’auto-validation est refusée", statut == 403, f"statut {statut}")

    # ------------------------------------------------------------------
    # Deux niveaux : un administrateur validé ne valide pas un administrateur
    # ------------------------------------------------------------------
    email_admin = f"recette.api.admin.{SUFFIXE}@exemple.test"
    statut, paire_admin_valide = appel(
        "POST",
        "/auth/register",
        {
            "email": email_admin,
            "password": "motdepasse2026",
            "first_name": "Recette",
            "last_name": "Porte",
            "role": "ADMIN",
            "department": "Opérations",
            "job_title": "Administratrice",
        },
    )
    etape("Compte administrateur inscrit", statut == 201, f"statut {statut}")
    if statut != 201 or not isinstance(paire_admin_valide, dict):
        return 1
    jeton_admin_valide = paire_admin_valide["access_token"]
    statut, profil_admin = appel("GET", "/auth/me", jeton=jeton_admin_valide)
    identifiant_admin_valide = profil_admin.get("id") if isinstance(profil_admin, dict) else None
    statut, _ = appel(
        "POST",
        f"/admin/comptes/{identifiant_admin_valide}/valider-role",
        jeton=jeton_admin,
    )
    etape(
        "La racine plateforme valide un compte administrateur",
        statut == 200,
        f"statut {statut}",
    )

    email_admin_second = f"recette.api.admin2.{SUFFIXE}@exemple.test"
    statut, paire_admin_second = appel(
        "POST",
        "/auth/register",
        {
            "email": email_admin_second,
            "password": "motdepasse2026",
            "first_name": "Recette",
            "last_name": "Porte",
            "role": "ADMIN",
            "department": "Opérations",
            "job_title": "Administratrice",
        },
    )
    if statut == 201 and isinstance(paire_admin_second, dict):
        statut, profil_second = appel("GET", "/auth/me", jeton=paire_admin_second["access_token"])
        identifiant_second = profil_second.get("id") if isinstance(profil_second, dict) else None
        statut, _ = appel(
            "POST",
            f"/admin/comptes/{identifiant_second}/valider-role",
            jeton=jeton_admin_valide,
        )
        etape(
            "Un administrateur validé ne valide pas un compte administrateur",
            statut == 403,
            f"statut {statut}",
        )

    # ------------------------------------------------------------------
    # Refus : le motif est conservé et présenté à la connexion
    # ------------------------------------------------------------------
    email_refuse = f"recette.api.refuse.{SUFFIXE}@exemple.test"
    motif = "Le service demandé n’existe pas dans cette équipe."
    statut, paire_refuse = appel(
        "POST",
        "/auth/register",
        {
            "email": email_refuse,
            "password": "motdepasse2026",
            "first_name": "Recette",
            "last_name": "Refus",
            "role": "EMPLOYEE",
            "department": "Opérations",
            "job_title": "Analyste",
        },
    )
    etape("Compte à refuser inscrit", statut == 201, f"statut {statut}")
    if statut != 201 or not isinstance(paire_refuse, dict):
        return 1
    statut, profil_refuse = appel("GET", "/auth/me", jeton=paire_refuse["access_token"])
    identifiant_refuse = profil_refuse.get("id") if isinstance(profil_refuse, dict) else None
    statut, _ = appel(
        "POST",
        f"/admin/comptes/{identifiant_refuse}/refuser-role",
        {"reason": motif},
        jeton=jeton_admin,
    )
    etape("Le refus du rôle est enregistré", statut == 200, f"statut {statut}")

    statut, refus = appel(
        "POST",
        "/auth/login",
        {"email": email_refuse, "password": "motdepasse2026"},
    )
    etape(
        "Le motif du refus est présenté à la connexion",
        statut == 403 and isinstance(refus, dict) and refus.get("detail") == motif,
        f"statut {statut}",
    )

    # Le refus n'est pas seulement enregistré : il sort de la file et reste
    # visible dans l'annuaire, avec son motif. C'est ce que voit l'interface
    # quand elle rafraîchit la file d'attente.
    statut, file_apres_refus = appel("GET", "/admin/comptes/en-attente", jeton=jeton_admin)
    etape(
        "Le compte refusé quitte la file d’attente",
        statut == 200
        and isinstance(file_apres_refus, dict)
        and all(
            compte.get("email") != email_refuse for compte in file_apres_refus.get("accounts", [])
        ),
        f"{file_apres_refus.get('total')} en attente" if isinstance(file_apres_refus, dict) else "",
    )

    statut, annuaire = appel("GET", "/admin/comptes", jeton=jeton_admin)
    refuse_annuaire = (
        next(
            (
                compte
                for compte in annuaire
                if isinstance(compte, dict) and compte.get("email") == email_refuse
            ),
            None,
        )
        if isinstance(annuaire, list)
        else None
    )
    etape(
        "L’annuaire présente le compte comme refusé, avec son motif",
        statut == 200
        and isinstance(refuse_annuaire, dict)
        and refuse_annuaire.get("is_active") is False
        and refuse_annuaire.get("role_rejection_reason") == motif,
    )

    # Le refus désactive le compte : le jeton délivré avant la décision ne
    # vaut plus (401, identifiant invalide). Un compte en attente, lui, reste
    # actif mais sans rôle validé (403). Les deux sont sans accès protégé,
    # par deux chemins distincts.
    statut, _ = appel("GET", "/profil/competences", jeton=paire_refuse["access_token"])
    etape(
        "Le compte refusé n’accède à aucun espace protégé",
        statut == 401,
        f"statut {statut} (compte désactivé)",
    )

    statut, paire_pendante = appel(
        "POST",
        "/auth/register",
        {
            "email": f"recette.api.pendant.{SUFFIXE}@exemple.test",
            "password": "motdepasse2026",
            "first_name": "Recette",
            "last_name": "Attente",
            "role": "EMPLOYEE",
            "department": "Opérations",
            "job_title": "Analyste",
        },
    )
    if statut == 201 and isinstance(paire_pendante, dict):
        statut, attente = appel("GET", "/profil/competences", jeton=paire_pendante["access_token"])
        etape(
            "Le compte en attente n’accède à aucun espace protégé",
            statut == 403
            and isinstance(attente, dict)
            and "validation" in str(attente.get("detail", "")).lower(),
            f"statut {statut}",
        )

    statut, sources_plateforme = appel("GET", "/admin/sources", jeton=jeton_admin)
    etape(
        "Les sources de collecte de la plateforme sont agrégées par le serveur",
        statut == 200
        and isinstance(sources_plateforme, list)
        and all(isinstance(source, dict) and source.get("code") for source in sources_plateforme),
        f"{len(sources_plateforme)} source(s)" if isinstance(sources_plateforme, list) else "",
    )

    # Le collaborateur du jeu de démonstration porte les compétences et les
    # écarts : c'est son espace que l'interface consomme.
    statut, paire_demo = connexion(DEMO_EMAIL, DEMO_PASSWORD)
    etape("Connexion du collaborateur de démonstration", statut == 200, f"statut {statut}")
    if statut != 200:
        return 1
    jeton = paire_demo["access_token"]
    rafraichissement = paire_demo["refresh_token"]

    # ------------------------------------------------------------------
    # Le compte renvoie bien le rôle demandé
    # ------------------------------------------------------------------
    statut, compte = appel("GET", "/auth/me", jeton=jeton)
    etape(
        "Le serveur renvoie le rôle et l’identifiant métier",
        statut == 200
        and isinstance(compte, dict)
        and compte.get("role") == "EMPLOYEE"
        and bool(compte.get("employee_id")),
        f"{compte.get('role')} / {compte.get('employee_id')}" if isinstance(compte, dict) else "",
    )
    employe = compte.get("employee_id") if isinstance(compte, dict) else None

    # ------------------------------------------------------------------
    # Rotation du jeton : l'ancien est révoqué
    # ------------------------------------------------------------------
    statut, nouvelle = appel("POST", "/auth/refresh", {"refresh_token": rafraichissement})
    etape("Renouvellement de session", statut == 200, f"statut {statut}")
    if statut == 200 and isinstance(nouvelle, dict):
        jeton = nouvelle["access_token"]
        statut, _ = appel("POST", "/auth/refresh", {"refresh_token": rafraichissement})
        etape("L’ancien jeton de rafraîchissement est révoqué", statut != 200, f"statut {statut}")

    # ------------------------------------------------------------------
    # Espace du collaborateur
    # ------------------------------------------------------------------
    statut, profil = appel("GET", "/profil", jeton=jeton)
    etape(
        "Profil du collaborateur",
        statut == 200 and isinstance(profil, dict) and profil.get("employee_id") == employe,
    )

    statut, competences = appel("GET", "/profil/competences", jeton=jeton)
    etape(
        "Compétences et écarts",
        statut == 200
        and isinstance(competences, dict)
        and "skills" in competences
        and "gaps" in competences,
        f"{len(competences.get('skills', []))} compétences, "
        f"{len(competences.get('gaps', []))} écarts"
        if isinstance(competences, dict)
        else "",
    )

    statut, historique = appel("GET", "/profil/competences/historique", jeton=jeton)
    etape("Historique des niveaux", statut == 200 and isinstance(historique, list))

    statut, consentements = appel("GET", "/profil/consentements", jeton=jeton)
    etape(
        "Consentements distincts",
        statut == 200 and isinstance(consentements, dict) and "collect" in consentements,
    )

    # ------------------------------------------------------------------
    # Collecte : l-space collaborateur est visible, l’audit ne l’est pas
    # ------------------------------------------------------------------
    statut, evenements = appel("GET", "/collecte/evenements", jeton=jeton)
    etape("Fil de collecte", statut == 200 and isinstance(evenements, list))

    statut, _ = appel("GET", "/audit", jeton=jeton)
    etape("Journal d’audit refusé au collaborateur", statut == 403, f"statut {statut}")

    statut, _ = appel("GET", "/rh/kpi", jeton=jeton)
    etape("Agrégats RH refusés au collaborateur", statut == 403, f"statut {statut}")

    # ------------------------------------------------------------------
    # Formation : demande, curriculum, preuve, unité
    # ------------------------------------------------------------------
    ecarts = competences.get("gaps", []) if isinstance(competences, dict) else []
    # Un écart déjà repris porte une demande active : le serveur refuse
    # alors d'en ouvrir une seconde. La recette vise donc un écart libre.
    demandes = appel("GET", "/formations/demandes", jeton=jeton)[1] or []
    ecarts_occupes = {demande.get("gap_id") for demande in demandes}
    libres = [ecart for ecart in ecarts if ecart["id"] not in ecarts_occupes]
    if not libres:
        etape("Un écart est disponible pour la formation", False, "tous les écarts sont repris")
        return 1
    ecart = libres[0]
    statut, demande = appel(
        "POST",
        "/formations/demandes",
        {
            "gap_id": ecart["id"],
            "format": "PRACTICAL",
            "justification": "Écart observé pendant la collecte.",
        },
        jeton=jeton,
    )
    etape(
        "Demande de formation créée",
        statut == 201
        and isinstance(demande, dict)
        and bool(demande.get("subject"))
        and bool(demande.get("employee_name")),
        f"{demande.get('subject')} / {demande.get('employee_name')}"
        if isinstance(demande, dict)
        else "",
    )
    if statut != 201 or not isinstance(demande, dict):
        return 1
    demande_id = demande["id"]

    statut, programme = appel("GET", f"/formations/demandes/{demande_id}/programme", jeton=jeton)
    etape(
        "Curriculum complet servi par le serveur",
        statut == 200 and isinstance(programme, dict) and programme.get("pass_score") == 75,
        f"seuil {programme.get('pass_score')}" if isinstance(programme, dict) else "",
    )
    if statut != 200 or not isinstance(programme, dict):
        return 1

    # Le superviseur décide : le collaborateur ne le peut pas.
    statut, _ = appel(
        "POST",
        f"/formations/demandes/{demande_id}/decision",
        {"decision": "APPROVE", "note": "Parcours approuvé."},
        jeton=jeton,
    )
    etape("Le collaborateur ne décide pas", statut == 403, f"statut {statut}")

    # Un compte superviseur décide réellement : son rôle doit d'abord être
    # validé par un administrateur.
    email_gestion = f"recette.api.manager.{SUFFIXE}@exemple.test"
    statut, paire_gestion = appel(
        "POST",
        "/auth/register",
        {
            "email": email_gestion,
            "password": "motdepasse2026",
            "first_name": "Recette",
            "last_name": "Gestion",
            "role": "MANAGER",
            "department": "Opérations",
            "job_title": "Responsable",
        },
    )
    etape("Compte superviseur créé", statut == 201, f"statut {statut}")
    if statut != 201 or not isinstance(paire_gestion, dict):
        return 1
    jeton_gestion = paire_gestion["access_token"]

    statut, profil_gestion = appel("GET", "/auth/me", jeton=jeton_gestion)
    identifiant_gestion = profil_gestion.get("id") if isinstance(profil_gestion, dict) else None
    statut, _ = appel(
        "POST",
        f"/admin/comptes/{identifiant_gestion}/valider-role",
        jeton=jeton_admin,
    )
    etape("Rôle superviseur validé", statut == 200, f"statut {statut}")

    # ------------------------------------------------------------------
    # Encadrant direct : l'affectation est une décision administrative
    # ------------------------------------------------------------------
    statut, annuaire = appel("GET", "/admin/comptes", jeton=jeton_admin)
    etape(
        "Annuaire des comptes servi par le serveur",
        statut == 200 and isinstance(annuaire, list),
        f"{len(annuaire)} compte(s)" if isinstance(annuaire, list) else "",
    )
    comptes = (
        {compte.get("email"): compte for compte in annuaire if isinstance(compte, dict)}
        if isinstance(annuaire, list)
        else {}
    )
    identifiant_collaborateur = comptes.get(DEMO_EMAIL, {}).get("id")
    identifiant_encadrant_demo = comptes.get(MANAGER_EMAIL, {}).get("id")

    # Un second encadrant, sans équipe : il sert de témoin de non-fuite.
    email_encadrant_2 = f"recette.api.manager2.{SUFFIXE}@exemple.test"
    statut, paire_encadrant_2 = appel(
        "POST",
        "/auth/register",
        {
            "email": email_encadrant_2,
            "password": "motdepasse2026",
            "first_name": "Recette",
            "last_name": "Voisine",
            "role": "MANAGER",
            "department": "Opérations",
            "job_title": "Responsable",
        },
    )
    jeton_encadrant_2 = (
        paire_encadrant_2.get("access_token") if isinstance(paire_encadrant_2, dict) else None
    )
    identifiant_encadrant_2 = None
    if jeton_encadrant_2:
        statut, profil_encadrant_2 = appel("GET", "/auth/me", jeton=jeton_encadrant_2)
        identifiant_encadrant_2 = (
            profil_encadrant_2.get("id") if isinstance(profil_encadrant_2, dict) else None
        )
        statut, _ = appel(
            "POST",
            f"/admin/comptes/{identifiant_encadrant_2}/valider-role",
            jeton=jeton_admin,
        )
        etape("Second encadrant inscrit et validé", statut == 200, f"statut {statut}")

    # L'affectation de l'encadrant direct : administrateur seul.
    statut, _ = appel(
        "PUT",
        f"/admin/comptes/{identifiant_collaborateur}/encadrant",
        {"manager_id": identifiant_gestion},
        jeton=jeton_gestion,
    )
    etape(
        "L’affectation d’un encadrant est réservée à l’administrateur",
        statut == 403,
        f"statut {statut}",
    )

    statut, _ = appel(
        "PUT",
        f"/admin/comptes/{identifiant_collaborateur}/encadrant",
        {"manager_id": identifiant_collaborateur},
        jeton=jeton_admin,
    )
    etape(
        "Un compte collaborateur ne peut pas être désigné encadrant",
        statut == 409,
        f"statut {statut}",
    )

    statut, affectation = appel(
        "PUT",
        f"/admin/comptes/{identifiant_collaborateur}/encadrant",
        {"manager_id": identifiant_gestion},
        jeton=jeton_admin,
    )
    etape(
        "L’administrateur affecte l’encadrant direct du collaborateur",
        statut == 200
        and isinstance(affectation, dict)
        and affectation.get("manager_id") == identifiant_gestion,
        f"statut {statut}",
    )

    statut, profil_collaborateur = appel("GET", "/auth/me", jeton=jeton)
    etape(
        "Le collaborateur connaît son encadrant direct",
        statut == 200
        and isinstance(profil_collaborateur, dict)
        and profil_collaborateur.get("manager_id") == identifiant_gestion,
    )

    # ------------------------------------------------------------------
    # Espace d'encadrement : membres et compétences de l'équipe
    # ------------------------------------------------------------------
    # L'encadrant affecté vient de recevoir le collaborateur de
    # démonstration : il doit lire son équipe, son identité professionnelle et
    # ses compétences — sans que son voisin puisse les lire.
    statut, membres = appel("GET", "/equipe/membres", jeton=jeton_gestion)
    etape(
        "L’encadrant lit les membres de son équipe",
        statut == 200
        and isinstance(membres, list)
        and any(membre.get("employee_id") == employe for membre in membres),
        f"{len(membres)} membre(s)" if isinstance(membres, list) else "",
    )
    etape(
        "Chaque membre porte son identité professionnelle",
        isinstance(membres, list)
        and all(
            isinstance(membre, dict)
            and membre.get("employee_id")
            and membre.get("full_name")
            and membre.get("status")
            for membre in membres
        ),
    )

    statut, competences_equipe = appel("GET", "/equipe/competences", jeton=jeton_gestion)
    etape(
        "L’encadrant lit les compétences de son équipe",
        statut == 200
        and isinstance(competences_equipe, list)
        and any(item.get("employee_id") == employe for item in competences_equipe),
        f"{len(competences_equipe)} compétence(s)" if isinstance(competences_equipe, list) else "",
    )
    etape(
        "Chaque compétence d’équipe porte son collaborateur et sa source",
        isinstance(competences_equipe, list)
        and all(
            isinstance(item, dict)
            and item.get("employee_id")
            and item.get("code")
            and item.get("source")
            and "level" in item
            and "evaluated" in item
            for item in competences_equipe
        ),
    )
    etape(
        "Une compétence non évaluée n’expose aucun niveau",
        isinstance(competences_equipe, list)
        and all(
            item.get("level") is None or item.get("evaluated") is True
            for item in competences_equipe
        ),
    )

    if jeton_encadrant_2:
        statut, competences_voisine = appel("GET", "/equipe/competences", jeton=jeton_encadrant_2)
        etape(
            "Un autre encadrant ne lit pas les compétences de l’équipe voisine",
            statut == 200
            and isinstance(competences_voisine, list)
            and not any(item.get("employee_id") == employe for item in competences_voisine),
        )

    statut, _ = appel("GET", "/equipe/competences", jeton=jeton)
    etape(
        "Le collaborateur n’accède pas aux compétences d’équipe",
        statut == 403,
        f"statut {statut}",
    )

    # Cloisonnement : l'encadrant affected voit la demande, son voisin non.
    statut, file_equipe = appel("GET", "/formations/validations", jeton=jeton_gestion)
    etape(
        "L’encadrant voit la demande de son équipe dans sa file de validation",
        statut == 200
        and isinstance(file_equipe, list)
        and any(item.get("id") == demande_id for item in file_equipe),
    )

    if jeton_encadrant_2:
        statut, file_voisine = appel("GET", "/formations/validations", jeton=jeton_encadrant_2)
        etape(
            "Un autre encadrant ne voit pas la demande de l’équipe voisine",
            statut == 200
            and isinstance(file_voisine, list)
            and not any(item.get("id") == demande_id for item in file_voisine),
        )

        statut, _ = appel(
            "POST",
            f"/formations/demandes/{demande_id}/decision",
            {"decision": "APPROVE", "note": "Tentative hors équipe."},
            jeton=jeton_encadrant_2,
        )
        etape(
            "Un autre encadrant ne décide pas sur la demande de l’équipe voisine",
            statut == 403,
            f"statut {statut}",
        )

        statut, _ = appel("GET", f"/formations/demandes/{demande_id}", jeton=jeton_encadrant_2)
        etape(
            "Un autre encadrant ne lit pas la demande de l’équipe voisine",
            statut == 403,
            f"statut {statut}",
        )

        statut, notifications_voisine = appel("GET", "/notifications", jeton=jeton_encadrant_2)
        etape(
            "Un autre encadrant ne voit pas les notifications de l’équipe voisine",
            statut == 200
            and isinstance(notifications_voisine, list)
            and not any(item.get("employee_id") == employe for item in notifications_voisine),
        )

    statut, _ = appel(
        "POST",
        f"/formations/demandes/{demande_id}/decision",
        {"decision": "APPROVE", "note": "Parcours approuvé par la recette."},
        jeton=jeton_gestion,
    )
    etape("Approbation par le superviseur", statut == 200, f"statut {statut}")

    # L'affectation de démonstration est restaurée : la recette ne laisse pas
    # l'organisation du jeu de démonstration dans un état étranger.
    if identifiant_encadrant_demo:
        statut, _ = appel(
            "PUT",
            f"/admin/comptes/{identifiant_collaborateur}/encadrant",
            {"manager_id": identifiant_encadrant_demo},
            jeton=jeton_admin,
        )
        etape(
            "L’encadrant du jeu de démonstration est restauré",
            statut == 200,
            f"statut {statut}",
        )

    statut, file = appel("GET", "/formations/validations", jeton=jeton_gestion)
    etape("File de validation", statut == 200 and isinstance(file, list))

    statut, equipe = appel("GET", "/formations/equipe", jeton=jeton_gestion)
    etape("Suivi d’équipe", statut == 200 and isinstance(equipe, list))

    # Le collaborateur démarre et termine une unité avec une preuve.
    statut, _ = appel("POST", f"/formations/demandes/{demande_id}/demarrer", {}, jeton=jeton)
    etape("Démarrage du parcours", statut == 200, f"statut {statut}")

    contenu = programme.get("content", {})
    unites = unites_du_curriculum(contenu)
    if not unites:
        etape("Le curriculum expose des unités", False, str(list(contenu.keys())))
        return 1

    # Le collaborateur parcourt tout le curriculum : chaque unité est prouvée
    # puis terminée, dans l'ordre imposé par le serveur.
    premiere_preuve = None
    toutes_validees = True
    for unite in unites:
        unite_id = unite["id"]
        notion = notion_de_l_unite(contenu, unite_id)
        minutes = int(unite.get("minutes") or 30)
        statut, preuve = appel(
            "POST",
            f"/formations/demandes/{demande_id}/preuves",
            {
                "unit_id": unite_id,
                "kind": "COMMANDES",
                "narrative": restitution(notion, unite.get("title", unite_id)),
                "duration_minutes": minutes,
                "commands": [f"atelier {unite_id} — étape contrôlée"],
                "outputs": [
                    f"Relevé de l’atelier « {unite.get('title', unite_id)} » : "
                    "commandes exécutées et résultat observé, consignés dans le rapport.",
                ],
                "steps": [{"label": "Atelier exécuté de bout en bout", "done": True}],
                "criteria": [
                    {
                        "label": unite.get("title", unite_id),
                        "done": True,
                        "detail": (
                            f"Observation consignée pendant l’atelier « "
                            f"{unite.get('title', unite_id)} » : commandes réellement "
                            "exécutées, sortie relevée et critère vérifié sur pièces."
                        ),
                    }
                ],
            },
            jeton=jeton,
        )
        if premiere_preuve is None:
            premiere_preuve = (statut, preuve)
        if statut != 200 or not isinstance(preuve, dict) or preuve.get("verdict") != "VALIDE":
            toutes_validees = False
            print(
                f"     unité {unite_id} : statut {statut}, "
                f"verdict {preuve.get('verdict') if isinstance(preuve, dict) else '—'}, "
                f"écarts {preuve.get('gaps') if isinstance(preuve, dict) else '—'}"
            )
            break

        statut, _ = appel(
            "POST",
            f"/formations/demandes/{demande_id}/unites/{unite_id}/terminer",
            {},
            jeton=jeton,
        )
        if statut != 200:
            toutes_validees = False
            print(f"     unité {unite_id} non terminable : statut {statut}")
            break

    etape(
        "Preuve d’étape acceptée et vérifiée",
        premiere_preuve is not None
        and premiere_preuve[0] == 200
        and isinstance(premiere_preuve[1], dict)
        and premiere_preuve[1].get("verdict") in {"VALIDE", "INCOMPLET", "REJETE"},
        f"verdict {premiere_preuve[1].get('verdict') if premiere_preuve else '—'}",
    )
    etape(
        "Curriculum entier suivi et validé",
        toutes_validees,
        f"{len(unites)} unité(s)",
    )

    statut, progression = appel(
        "GET", f"/formations/demandes/{demande_id}/progression", jeton=jeton
    )
    etape(
        "Temps crédité = durée du curriculum",
        statut == 200
        and isinstance(progression, dict)
        and progression.get("percent") == 100
        and sum(int(unite.get("minutesSpent") or 0) for unite in progression.get("units", []))
        == sum(int(unite.get("minutes") or 0) for unite in unites),
        f"{progression.get('percent')}%" if isinstance(progression, dict) else "",
    )

    # Preuve de fin puis clôture : l'évaluation ne s'ouvre qu'ensuite.
    statut, _ = appel(
        "POST",
        f"/formations/demandes/{demande_id}/preuve-fin",
        {
            "proof": (
                "Dossier de fin déposé : travail réalisé, résultat observé et "
                "procédure de reprise documentée pour l’ensemble du parcours."
            )
        },
        jeton=jeton,
    )
    etape("Preuve de fin déposée", statut == 200, f"statut {statut}")

    statut, cloture = appel("POST", f"/formations/demandes/{demande_id}/cloturer", {}, jeton=jeton)
    etape(
        "Parcours clôturé par le serveur",
        statut == 200 and isinstance(cloture, dict) and cloture.get("status") == "COMPLETED",
        cloture.get("status") if isinstance(cloture, dict) else "",
    )

    # ------------------------------------------------------------------
    # Évaluation : la méthode est choisie après la formation
    # ------------------------------------------------------------------
    statut, epreuves = appel("GET", f"/evaluations/demandes/{demande_id}/epreuves", jeton=jeton)
    etape("Aucune épreuve avant choix de méthode", statut == 200 and not epreuves)

    statut, epreuve = appel(
        "POST",
        f"/evaluations/demandes/{demande_id}/epreuves",
        {"method": "KNOWLEDGE_TEST"},
        jeton=jeton,
    )
    etape("Épreuve ouverte après la formation", statut == 201, f"statut {statut}")
    if statut == 201 and isinstance(epreuve, dict):
        epreuve_id = epreuve["id"]
        statut, _ = appel("POST", f"/evaluations/epreuves/{epreuve_id}/demarrer", {}, jeton=jeton)
        etape("Passation démarrée", statut == 200, f"statut {statut}")

        statut, brouillon = appel(
            "POST",
            f"/evaluations/epreuves/{epreuve_id}/brouillon",
            {"answers": {"q1": "Réponse conservée"}},
            jeton=jeton,
        )
        etape(
            "Brouillon conservé pendant la passation",
            statut == 200
            and isinstance(brouillon, dict)
            and brouillon.get("answers", {}).get("q1") == "Réponse conservée",
        )

    # ------------------------------------------------------------------
    # Espaces par rôle : agrégats RH calculés, audit réservé à l'administrateur
    # ------------------------------------------------------------------
    statut, paire_rh = connexion(RH_EMAIL, DEMO_PASSWORD)
    etape("Connexion du compte ressources humaines", statut == 200, f"statut {statut}")
    jeton_rh = paire_rh.get("access_token") if isinstance(paire_rh, dict) else None

    # ------------------------------------------------------------------
    # Espace d'encadrement : résultats d'équipe et certificats
    # ------------------------------------------------------------------
    statut, paire_manager = connexion(MANAGER_EMAIL, DEMO_PASSWORD)
    etape("Connexion du compte encadrant", statut == 200, f"statut {statut}")
    jeton_manager = paire_manager.get("access_token") if isinstance(paire_manager, dict) else None

    if jeton_manager:
        statut, resultats_equipe = appel("GET", "/evaluations/equipe", jeton=jeton_manager)
        etape(
            "L’encadrant lit les résultats d’évaluation de son équipe",
            statut == 200 and isinstance(resultats_equipe, list),
            f"{len(resultats_equipe)} résultat(s)" if isinstance(resultats_equipe, list) else "",
        )
        etape(
            "Chaque résultat d’équipe porte son collaborateur et sa correction",
            isinstance(resultats_equipe, list)
            and all(
                isinstance(resultat, dict)
                and resultat.get("employee_id")
                and resultat.get("employee_name")
                and resultat.get("decision")
                and resultat.get("score") is not None
                for resultat in resultats_equipe
            ),
        )

        statut, certificats_equipe = appel("GET", "/evaluations/certificats", jeton=jeton_manager)
        etape(
            "L’encadrant lit les certificats de son équipe",
            statut == 200 and isinstance(certificats_equipe, list),
            f"{len(certificats_equipe)} certificat(s)"
            if isinstance(certificats_equipe, list)
            else "",
        )

    statut, _ = appel("GET", "/evaluations/equipe", jeton=jeton)
    etape("Le collaborateur n’accède pas aux résultats d’équipe", statut == 403, f"statut {statut}")

    if jeton_rh:
        statut, _ = appel("GET", "/evaluations/equipe", jeton=jeton_rh)
        etape(
            "Les ressources humaines n’accèdent pas aux résultats nominatifs",
            statut == 403,
            f"statut {statut}",
        )

    if jeton_rh:
        statut, kpis = appel("GET", "/rh/kpi", jeton=jeton_rh)
        etape(
            "Les 13 indicateurs sont calculés par le serveur",
            statut == 200 and isinstance(kpis, list) and len(kpis) == 13,
            f"{len(kpis)} indicateur(s)" if isinstance(kpis, list) else "",
        )
        etape(
            "Chaque indicateur expose sa définition et sa valeur",
            isinstance(kpis, list)
            and all(
                isinstance(kpi, dict) and kpi.get("definition") and "current" in kpi for kpi in kpis
            ),
        )

        # Un besoin est agrégé : il compte les collaborateurs concernés, il ne
        # les nomme jamais. Le contrôle porte donc sur les identités, pas sur
        # le simple mot « employees ».
        identites = [
            str(valeur)
            for valeur in (employe, compte.get("full_name") if isinstance(compte, dict) else None)
            if valeur
        ]
        cles_identifiantes = {"employee_id", "employeeId", "email", "full_name", "name"}
        statut, besoins = appel("GET", "/rh/besoins", jeton=jeton_rh)
        etape(
            "Besoins agrégés, sans identité de collaborateur",
            statut == 200
            and isinstance(besoins, list)
            and all(not cles_identifiantes & set(besoin) for besoin in besoins)
            and not any(
                identite in json.dumps(besoins, ensure_ascii=False) for identite in identites
            ),
        )

        statut, _ = appel("GET", "/audit", jeton=jeton_rh)
        etape("Journal d’audit refusé aux ressources humaines", statut == 403, f"statut {statut}")

        # ------------------------------------------------------------------
        # Compteurs de la boucle et certificats agrégés : des volumes réels,
        # jamais l'espace personnel du compte connecté.
        # ------------------------------------------------------------------
        statut, boucle = appel("GET", "/rh/boucle", jeton=jeton_rh)
        etape(
            "Les compteurs de la boucle sont calculés par le serveur",
            statut == 200
            and isinstance(boucle, dict)
            and all(
                isinstance(boucle.get(cle), int) and boucle.get(cle, -1) >= 0
                for cle in (
                    "ecarts_detectes",
                    "parcours_generes",
                    "parcours_approuves",
                    "formations_terminees",
                    "evaluations_corrigees",
                    "certificats_delivres",
                )
            ),
            json.dumps(boucle, ensure_ascii=False) if isinstance(boucle, dict) else "",
        )
        etape(
            "Les compteurs de la boucle ne sont pas vides après la recette",
            isinstance(boucle, dict)
            and boucle.get("parcours_generes", 0) >= 1
            and boucle.get("certificats_delivres", 0) >= 1,
        )
        etape(
            "La boucle ne nomme aucun collaborateur",
            isinstance(boucle, dict)
            and not any(
                identite in json.dumps(boucle, ensure_ascii=False) for identite in identites
            ),
        )

        statut, certifications = appel("GET", "/rh/certifications", jeton=jeton_rh)
        etape(
            "Les certificats sont agrégés par le serveur",
            statut == 200
            and isinstance(certifications, dict)
            and isinstance(certifications.get("skills"), list)
            and isinstance(certifications.get("methods"), list)
            and isinstance(certifications.get("formats"), list)
            and isinstance(certifications.get("timeline"), list),
            f"{certifications.get('total')} certificat(s)"
            if isinstance(certifications, dict)
            else "",
        )
        etape(
            "La vue des certificats ne contient aucun nom ni identifiant",
            isinstance(certifications, dict)
            and not any(
                identite in json.dumps(certifications, ensure_ascii=False) for identite in identites
            ),
        )

    for jeton_interdit in (jeton, jeton_manager):
        if not jeton_interdit:
            continue
        statut, _ = appel("GET", "/rh/boucle", jeton=jeton_interdit)
        etape(
            "Les compteurs de la boucle sont réservés aux ressources humaines",
            statut == 403,
            f"statut {statut}",
        )
        statut, _ = appel("GET", "/rh/certifications", jeton=jeton_interdit)
        etape(
            "La vue agrégée des certificats est réservée aux ressources humaines",
            statut == 403,
            f"statut {statut}",
        )

    # ------------------------------------------------------------------
    # Notifications et clôture de session
    # ------------------------------------------------------------------
    statut, notifications = appel("GET", "/notifications", jeton=jeton)
    etape("Notifications du rôle", statut == 200 and isinstance(notifications, list))

    statut, _ = appel("POST", "/auth/logout", {"refresh_token": rafraichissement}, jeton=jeton)
    etape("Déconnexion", statut in {200, 204}, f"statut {statut}")

    print()
    print(f"RECETTE API : {ok} contrôle(s) réussi(s), {ko} échec(s).")
    return 1 if ko else 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        # La console Windows utilise un encodage local : les accents du
        # rapport doivent rester lisibles.
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(principal())
