"""Preuve de bout en bout du tuteur : HTTP -> worker -> Groq -> PostgreSQL.

Le script utilise **uniquement** l'API HTTP et la base de donnees : il ne
contourne aucune etape du produit. Il parle a un compte **synthetique**,
dans une organisation declaree synthetique : aucune donnee reelle ne part
vers le fournisseur.

Etapes :

1. connexion du collaborateur et de l'encadrant ;
2. creation d'une demande de formation au format « tutorat IA » ;
3. approbation par l'encadrant, puis demarrage du parcours ;
4. deux echanges avec le tuteur, en **reprise** de la conversation ;
5. verification des tours **en base**, et non dans la reponse HTTP.
"""

from __future__ import annotations

import io
import json
import sys
import time
from pathlib import Path

import urllib.error
import urllib.request

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))

from sqlalchemy import select  # noqa: E402

from app.core.db import SessionLocal  # noqa: E402
from app.core.tenant import contexte_organization  # noqa: E402
from app.models import Organization  # noqa: E402
from app.models.training import TutorTurn  # noqa: E402

BASE = "http://127.0.0.1:8010/api/v1"
EMAIL = "tuteur.e2e@exemple.invalid"
EMAIL_ENCADRANT = "encadrant.e2e@exemple.invalid"
MOT_DE_PASSE = "TuteurE2E!2026"


def _appel(
    methode: str, chemin: str, corps: dict | None = None, jeton: str | None = None
) -> tuple[int, object]:
    """Appel HTTP JSON, avec son code de retour."""
    donnees = json.dumps(corps).encode("utf-8") if corps is not None else None
    requete = urllib.request.Request(f"{BASE}{chemin}", data=donnees, method=methode)
    requete.add_header("Content-Type", "application/json")
    if jeton:
        requete.add_header("Authorization", f"Bearer {jeton}")
    try:
        with urllib.request.urlopen(requete, timeout=30) as reponse:
            brut = reponse.read().decode("utf-8")
            return reponse.status, json.loads(brut) if brut else None
    except urllib.error.HTTPError as erreur:
        brut = erreur.read().decode("utf-8")
        try:
            return erreur.code, json.loads(brut)
        except json.JSONDecodeError:
            return erreur.code, brut


def _connexion(email: str) -> str:
    """Ouvre une session et renvoie le jeton d'acces."""
    statut, corps = _appel("POST", "/auth/login", {"email": email, "password": MOT_DE_PASSE})
    if statut != 200:
        raise SystemExit(f"connexion impossible pour {email} : {statut} {corps}")
    return str(corps["access_token"])


def main() -> int:
    jeton = _connexion(EMAIL)
    jeton_encadrant = _connexion(EMAIL_ENCADRANT)
    print("1. connexion : OK (collaborateur et encadrant)")

    statut, ecarts = _appel("GET", "/profil/ecarts", jeton=jeton)
    if statut != 200:
        raise SystemExit(f"ecarts illisibles : {statut} {ecarts}")
    ecart = next((item for item in ecarts if item.get("basis") == "VERIFIED"), None)
    if ecart is None:
        raise SystemExit(f"aucun ecart verifie pour le collaborateur : {ecarts}")
    print(f"2. ecart verifie : {ecart['skill_code']} (niveau {ecart['current_level']} -> {ecart['target_level']})")

    statut, demande = _appel(
        "POST",
        "/formations/demandes",
        {
            "gap_id": ecart["id"],
            "format": "AI_TUTORED",
            "justification": "Combler l'ecart sur le cache de l'image Docker.",
        },
        jeton=jeton,
    )
    if statut == 409:
        # Une demande est deja active sur cet ecart : le script la
        # reutilise, il ne supprime rien.
        statut, actives = _appel("GET", "/formations/demandes", jeton=jeton)
        demande = next(
            (
                item
                for item in actives
                if item.get("gap_id") == ecart["id"]
                and item.get("status") in ("PENDING", "APPROVED", "IN_PROGRESS")
            ),
            None,
        )
        if demande is None:
            raise SystemExit(f"demande en double mais introuvable : {actives}")
        print(f"3. demande de formation existante : {demande['id']} ({demande['status']})")
    elif statut != 201:
        raise SystemExit(f"demande refusee : {statut} {demande}")
    else:
        request_id = demande["id"]
        print(f"3. demande de formation : {request_id} ({demande['status']})")
    request_id = demande["id"]

    if demande.get("status") == "PENDING":
        statut, decision = _appel(
            "POST",
            f"/formations/demandes/{request_id}/decision",
            {
                "decision": "APPROVE",
                "note": "Parcours approuve pour la preuve de bout en bout.",
            },
            jeton=jeton_encadrant,
        )
        if statut != 200:
            raise SystemExit(f"decision refusee : {statut} {decision}")
        print(f"4. decision encadrant : {decision['status']}")
    else:
        print(f"4. demande deja decidee : {demande['status']}")

    if demande.get("status") == "IN_PROGRESS":
        print("5. parcours deja demarre")
    else:
        statut, progression = _appel(
            "POST", f"/formations/demandes/{request_id}/demarrer", jeton=jeton
        )
        if statut != 200:
            raise SystemExit(f"demarrage refuse : {statut} {progression}")
        print(
            f"5. parcours demarre : {progression['percent']}% "
            f"(unite courante {progression['current_unit_id']})"
        )

    statut, programme = _appel(
        "GET", f"/formations/demandes/{request_id}/programme", jeton=jeton
    )
    if statut != 200:
        raise SystemExit(f"programme illisible : {statut} {programme}")
    contenu = programme.get("content") or {}
    unites = contenu.get("tutorSessions") or []
    if not unites:
        raise SystemExit(f"parcours sans unite : {sorted(contenu)}")
    unite_id = unites[0]["id"]
    print(f"6. unite visee : {unite_id}")

    statut, relu = _appel(
        "GET", f"/formations/demandes/{request_id}/tuteur/{unite_id}", jeton=jeton
    )
    depart = len(relu.get("tours") or []) if statut == 200 else 0
    print(f"6 bis. conversation existante : {depart} tour(s)")

    messages = [
        "J'ai observe que le cache de l'image Docker n'est invalide qu'a la compilation. Est-ce normal ?",
        "Donc une edition du Dockerfile invalide tout le cache ? Quelle commande je lance pour le voir ?",
    ]
    for numero, message in enumerate(messages, start=1):
        attendus_tours = depart + numero * 2
        statut, conversation = _appel(
            "POST",
            f"/formations/demandes/{request_id}/tuteur/{unite_id}",
            {"message": message},
            jeton=jeton,
        )
        if statut != 202:
            raise SystemExit(f"message refuse ({statut}) : {conversation}")
        print(f"7.{numero} message envoye au tuteur, statut agent : {conversation['agent']['statut']}")
        # Le worker traite le travail : on attend la reponse du tuteur.
        for _ in range(40):
            statut, relu = _appel(
                "GET", f"/formations/demandes/{request_id}/tuteur/{unite_id}", jeton=jeton
            )
            tours = relu.get("tours") or []
            if len(tours) >= attendus_tours:
                break
            time.sleep(3)
        else:
            raise SystemExit("le tuteur n'a pas repondu dans le delai imparti")
        tuteurs = [t for t in tours[depart:] if t["role"] == "TUTEUR"]
        if not tuteurs or not tuteurs[-1].get("contenu"):
            raise SystemExit("le tuteur n'a produit aucune reponse pour ce message")
        dernier = tuteurs[-1]
        print(f"      reponse du tuteur : {str(dernier['contenu'])[:140]}")

    # Verification **en base** : c'est la source de verite.
    session = SessionLocal()
    try:
        organisation = session.scalar(select(Organization).where(Organization.slug == "preuve-t7"))
        with contexte_organization(organisation.id):
            tours = list(
                session.scalars(
                    select(TutorTurn)
                    .where(TutorTurn.request_id == request_id)
                    .order_by(TutorTurn.sequence)
                ).all()
            )
    finally:
        session.close()

    print(f"8. tours conserves en base : {len(tours)}")
    for tour in tours:
        print(
            f"   #{tour.sequence} {tour.role:14s} "
            f"comprehension={tour.comprehension!s:9s} run={str(tour.agent_run_id)[:8]}"
        )
    roles = [tour.role for tour in tours]
    nouveaux = tours[depart:]
    # La preuve porte sur les **nouveaux** tours : l'historique peut deja
    # contenir des echanges anterieurs (rejeu du script). On verifie malgre
    # tout l'integrite globale : rangs continus, contenus non vides, chaque
    # reponse de tuteur rattachee a une production du modele.
    if len(nouveaux) < 4:
        print(f"ECHEC : seulement {len(nouveaux)} tour(s) ajoute(s), 4 attendus")
        return 1
    nouveaux_roles = [tour.role for tour in nouveaux[:4]]
    if nouveaux_roles != ["COLLABORATEUR", "TUTEUR", "COLLABORATEUR", "TUTEUR"]:
        print(f"ECHEC : roles des nouveaux tours {nouveaux_roles}")
        return 1
    if [tour.sequence for tour in tours] != list(range(1, len(tours) + 1)):
        print("ECHEC : rangs de conversation incorrects")
        return 1
    if [tour.sequence for tour in nouveaux[:4]] != list(range(depart + 1, depart + 5)):
        print("ECHEC : rangs des nouveaux tours incorrects")
        return 1
    if not all(tour.contenu for tour in tours):
        print("ECHEC : un tour est vide")
        return 1
    tuteurs = [tour for tour in tours if tour.role == "TUTEUR"]
    if not all(tour.agent_run_id for tour in tuteurs):
        print("ECHEC : une reponse du tuteur n'est pas rattachee a une production du modele")
        return 1
    nouveaux_tuteurs = [tour for tour in nouveaux if tour.role == "TUTEUR"]
    if not nouveaux_tuteurs or not all(tour.agent_run_id for tour in nouveaux_tuteurs):
        print("ECHEC : les nouvelles reponses du tuteur ne sont pas rattachees a une production")
        return 1
    print("9. conversation reprenable et complete : OK")
    return 0


if __name__ == "__main__":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
    raise SystemExit(main())
