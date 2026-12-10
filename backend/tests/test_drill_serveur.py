"""Sécurité du barème des drills : le serveur corrige, le navigateur ne sait pas.

Avant ce lot, la réponse HTTP du programme INTERACTIVE contenait
`correctIndexes` et `explanation` : le collaborateur lisait la bonne réponse
et son explication **avant** de répondre, et le score était calculé dans le
navigateur. Aucun score de drill n'était donc une preuve, et aucun certificat
ne pouvait reposer dessus.

Ces tests verrouillent le comportement corrigé :

- le programme servi au navigateur ne contient plus de clé de correction,
  pour les sept formats ;
- la correction est faite par le serveur, à partir du barème conservé en base ;
- une preuve de deck n'est recevable que si le serveur a corrigé les drills ;
- un deck dont la maîtrise est sous le seuil ne peut pas être terminé ;
- un collaborateur ne corrige pas les drills d'un parcours qui n'est pas le sien.
"""

from typing import Any
from uuid import UUID

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db.seed import seed
from app.main import app
from app.models import Program, TrainingProgress
from app.services import drill_scoring

client = TestClient(app)

MOT_DE_PASSE = "Demo2026!"
MOT_DE_PASSE_INSCRIPTION = "MotDePasse2026!"

FORMATS = [
    "MULTIMEDIA",
    "INTERACTIVE",
    "PRACTICAL",
    "PROJECT",
    "SIMULATION",
    "AI_TUTORED",
    "COLLABORATIVE",
]

#: Champs qui ne doivent jamais quitter le serveur avant la soumission.
CHAMPS_INTERDITS = ("correctIndexes", "explanation")


# --- Outils de test ---------------------------------------------------------


def connexion(email: str = "soufiane.mechta@workadapt.demo") -> dict[str, str]:
    reponse = client.post("/api/v1/auth/login", json={"email": email, "password": MOT_DE_PASSE})
    assert reponse.status_code == 200, reponse.text
    return {"Authorization": f"Bearer {reponse.json()['access_token']}"}


def entetes_manager() -> dict[str, str]:
    return connexion("ahmed.elfellah@workadapt.demo")


def ecart(entetes: dict[str, str], code: str = "docker") -> str:
    reponse = client.get("/api/v1/profil/ecarts", headers=entetes)
    assert reponse.status_code == 200, reponse.text
    for item in reponse.json():
        if item["skill_code"] == code:
            return str(item["id"])
    raise AssertionError(f"écart {code} introuvable")


def demander(entetes: dict[str, str], format: str = "INTERACTIVE") -> dict:
    reponse = client.post(
        "/api/v1/formations/demandes",
        json={
            "gap_id": ecart(entetes),
            "format": format,
            "justification": "Combler l’écart Docker sur les gestes du poste.",
        },
        headers=entetes,
    )
    assert reponse.status_code == 201, reponse.text
    return reponse.json()


def programme(demande: dict, entetes: dict[str, str]) -> dict:
    reponse = client.get(f"/api/v1/formations/demandes/{demande['id']}/programme", headers=entetes)
    assert reponse.status_code == 200, reponse.text
    return reponse.json()


def decks(demande: dict, entetes: dict[str, str]) -> list[dict]:
    return programme(demande, entetes)["content"]["drillSets"]


def demarrer(demande: dict, entetes: dict[str, str], manager: dict[str, str]) -> None:
    """Approuve puis démarre le parcours : les drills deviennent corrigibles."""
    decision = client.post(
        f"/api/v1/formations/demandes/{demande['id']}/decision",
        json={"decision": "APPROVE", "note": "Curriculum complet, parcours validé."},
        headers=manager,
    )
    assert decision.status_code == 200, decision.text
    lancement = client.post(
        f"/api/v1/formations/demandes/{demande['id']}/demarrer", headers=entetes
    )
    assert lancement.status_code == 200, lancement.text


def contenu_conserve(session, demande: dict) -> dict[str, Any]:
    """Curriculum **conservé en base**, barème compris : c'est la source du serveur."""
    stocke = session.scalar(select(Program).where(Program.request_id == UUID(demande["id"])))
    assert stocke is not None
    return dict(stocke.content)


def bareme(session, demande: dict, deck_id: str) -> dict[str, list[int]]:
    """Barème du deck, lu dans la base : seul le serveur y a accès."""
    contenu = contenu_conserve(session, demande)
    deck = next(item for item in contenu["drillSets"] if item["id"] == deck_id)
    return {question["id"]: list(question["correctIndexes"]) for question in deck["drills"]}


def reponses_correctes(session, demande: dict, deck_id: str) -> dict[str, list[int]]:
    return bareme(session, demande, deck_id)


def reponses_fausses(session, demande: dict, deck_id: str) -> dict[str, list[int]]:
    """Réponses volontairement fausses : une option qui n'est pas la bonne."""
    contenu = contenu_conserve(session, demande)
    deck = next(item for item in contenu["drillSets"] if item["id"] == deck_id)
    fausses: dict[str, list[int]] = {}
    for question in deck["drills"]:
        attendus = set(question.get("correctIndexes") or [])
        candidates = [
            index for index in range(len(question.get("options") or [])) if index not in attendus
        ]
        fausses[question["id"]] = candidates[:1]
    return fausses


def preuve_de_deck(session, demande: dict, deck_id: str) -> dict:
    """Preuve solide d'un deck : cartes consultées, restitution et durée."""
    contenu = contenu_conserve(session, demande)
    deck = next(item for item in contenu["drillSets"] if item["id"] == deck_id)
    backs = " ".join(card["back"] for card in deck["cards"])
    return {
        "unit_id": deck_id,
        "narrative": (
            f"J’ai travaillé le deck {deck['notion']} et {deck['title']}. {backs} "
            "Chaque carte a été retournée et chaque drill vérifié par le serveur."
        ),
        "duration_minutes": deck["estimatedMinutes"],
        "kind": "CRITERIA",
        "steps": [
            {"label": f"Carte : {card['front']}", "done": True, "detail": "Carte consultée."}
            for card in deck["cards"]
        ],
        "criteria": [
            {"label": question["prompt"], "done": True, "detail": "Réponse proposée."}
            for question in deck["drills"]
        ],
        "decisions": [],
        "commands": [],
        "outputs": [],
    }


def deposer_reponses(
    demande: dict,
    deck_id: str,
    reponses: dict[str, list[int]],
    entetes: dict[str, str],
):
    return client.post(
        f"/api/v1/formations/demandes/{demande['id']}/drills/{deck_id}/reponses",
        json={"answers": reponses},
        headers=entetes,
    )


def cles_interdites(valeur: Any, chemin: str = "racine") -> list[str]:
    """Chemins des clés de correction trouvées dans une charge utile."""
    trouvees: list[str] = []
    if isinstance(valeur, dict):
        for cle, item in valeur.items():
            if cle in CHAMPS_INTERDITS:
                trouvees.append(f"{chemin}.{cle}")
            trouvees.extend(cles_interdites(item, f"{chemin}.{cle}"))
    elif isinstance(valeur, list):
        for index, item in enumerate(valeur):
            trouvees.extend(cles_interdites(item, f"{chemin}[{index}]"))
    return trouvees


# --- Le programme servi ne porte plus de barème -----------------------------


def test_programme_serve_sans_bareme_pour_les_sept_formats(session) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = connexion()
    manager = entetes_manager()

    for format in FORMATS:
        demande = demander(entetes, format)
        charge = programme(demande, entetes)

        assert cles_interdites(charge) == [], (
            f"le format {format} expose encore une clé de correction : "
            f"{cles_interdites(charge)}"
        )

        # La demande est close : l'écart peut accueillir un autre parcours.
        client.post(
            f"/api/v1/formations/demandes/{demande['id']}/decision",
            json={"decision": "REJECT", "note": "Format de test."},
            headers=manager,
        )


def test_le_bareme_reste_conserve_en_base(session) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = connexion()

    demande = demander(entetes, "INTERACTIVE")
    contenu = contenu_conserve(session, demande)

    questions = contenu["drillSets"][0]["drills"]
    assert questions
    assert all("correctIndexes" in question for question in questions)
    assert all("explanation" in question for question in questions)


def test_le_deck_serve_sans_correct_indexes(session) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = connexion()

    demande = demander(entetes, "INTERACTIVE")
    deck = decks(demande, entetes)[0]

    assert deck["drills"]
    for question in deck["drills"]:
        assert "correctIndexes" not in question
        assert "explanation" not in question
        assert question["prompt"]
        assert question["options"]


# --- La correction est faite par le serveur --------------------------------


def test_correction_serveur_des_reponses_correctes(session) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = connexion()
    demande = demander(entetes, "INTERACTIVE")
    demarrer(demande, entetes, entetes_manager())
    deck_id = decks(demande, entetes)[0]["id"]

    reponse = deposer_reponses(
        demande, deck_id, reponses_correctes(session, demande, deck_id), entetes
    )

    assert reponse.status_code == 200, reponse.text
    verdict = reponse.json()
    assert verdict["deck_id"] == deck_id
    assert verdict["score"] == 100
    assert verdict["passed"] is True
    assert verdict["threshold"] == 80
    assert verdict["answered"] == verdict["total"]
    assert len(verdict["results"]) == verdict["total"]


def test_correction_serveur_des_reponses_fausses(session) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = connexion()
    demande = demander(entetes, "INTERACTIVE")
    demarrer(demande, entetes, entetes_manager())
    deck_id = decks(demande, entetes)[0]["id"]

    reponse = deposer_reponses(
        demande, deck_id, reponses_fausses(session, demande, deck_id), entetes
    )

    assert reponse.status_code == 200, reponse.text
    verdict = reponse.json()
    assert verdict["score"] == 0
    assert verdict["passed"] is False
    assert all(resultat["correct"] is False for resultat in verdict["results"])


def test_le_verdict_conserve_les_reponses_corrigees(session) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = connexion()
    demande = demander(entetes, "INTERACTIVE")
    demarrer(demande, entetes, entetes_manager())
    deck_id = decks(demande, entetes)[0]["id"]

    deposer_reponses(
        demande, deck_id, reponses_correctes(session, demande, deck_id), entetes
    )

    session.expire_all()
    progress = session.scalar(
        select(TrainingProgress).where(TrainingProgress.request_id == UUID(demande["id"]))
    )
    assert progress is not None
    conserve = drill_scoring.resultat_conserve(progress.notes, deck_id)
    assert conserve is not None
    assert conserve["score"] == 100
    assert conserve["passed"] is True


def test_reponses_refusees_hors_parcours_demarre(session) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = connexion()
    demande = demander(entetes, "INTERACTIVE")
    deck_id = decks(demande, entetes)[0]["id"]

    reponse = deposer_reponses(
        demande, deck_id, reponses_correctes(session, demande, deck_id), entetes
    )

    assert reponse.status_code == 409
    assert "parcours" in reponse.json()["detail"].lower()


def test_reponses_refusees_sur_un_deck_inconnu(session) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = connexion()
    demande = demander(entetes, "INTERACTIVE")
    demarrer(demande, entetes, entetes_manager())

    reponse = deposer_reponses(demande, "deck-inexistant", {}, entetes)

    assert reponse.status_code == 404
    assert "deck" in reponse.json()["detail"].lower()


def test_un_collaborateur_ne_corrige_pas_les_drills_d_autrui(session, valider) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = connexion()
    demande = demander(entetes, "INTERACTIVE")
    demarrer(demande, entetes, entetes_manager())
    deck_id = decks(demande, entetes)[0]["id"]

    email = "camille.durand@workadapt.demo"
    inscription = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": MOT_DE_PASSE_INSCRIPTION,
            "first_name": "Camille",
            "last_name": "Durand",
            "role": "EMPLOYEE",
        },
    )
    assert inscription.status_code == 201, inscription.text
    valider(email)
    autre = connexion_compte_inscrit(email)

    reponse = deposer_reponses(demande, deck_id, {}, autre)

    assert reponse.status_code == 403
    assert "appartient" in reponse.json()["detail"].lower()


def connexion_compte_inscrit(email: str) -> dict[str, str]:
    reponse = client.post(
        "/api/v1/auth/login", json={"email": email, "password": MOT_DE_PASSE_INSCRIPTION}
    )
    assert reponse.status_code == 200, reponse.text
    return {"Authorization": f"Bearer {reponse.json()['access_token']}"}


# --- La preuve d'un deck repose sur la correction serveur --------------------


def test_preuve_refusee_sans_correction_serveur(session) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = connexion()
    demande = demander(entetes, "INTERACTIVE")
    demarrer(demande, entetes, entetes_manager())
    deck_id = decks(demande, entetes)[0]["id"]

    reponse = client.post(
        f"/api/v1/formations/demandes/{demande['id']}/preuves",
        json=preuve_de_deck(session, demande, deck_id),
        headers=entetes,
    )

    assert reponse.status_code == 409
    assert "drills" in reponse.json()["detail"].lower() or "parcours" in reponse.json()[
        "detail"
    ].lower()


def test_preuve_refusee_si_la_maitrise_est_sous_le_seuil(session) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = connexion()
    demande = demander(entetes, "INTERACTIVE")
    demarrer(demande, entetes, entetes_manager())
    deck_id = decks(demande, entetes)[0]["id"]
    deposer_reponses(demande, deck_id, reponses_fausses(session, demande, deck_id), entetes)

    reponse = client.post(
        f"/api/v1/formations/demandes/{demande['id']}/preuves",
        json=preuve_de_deck(session, demande, deck_id),
        headers=entetes,
    )

    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert corps["verdict"] == "INCOMPLET"
    assert corps["verified"] is False
    assert any("maîtrise" in gap.lower() for gap in corps["gaps"])


def test_deck_valide_par_le_serveur_peut_etre_termine(session) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = connexion()
    demande = demander(entetes, "INTERACTIVE")
    demarrer(demande, entetes, entetes_manager())
    deck_id = decks(demande, entetes)[0]["id"]
    deposer_reponses(
        demande, deck_id, reponses_correctes(session, demande, deck_id), entetes
    )

    preuve = client.post(
        f"/api/v1/formations/demandes/{demande['id']}/preuves",
        json=preuve_de_deck(session, demande, deck_id),
        headers=entetes,
    )
    assert preuve.status_code == 200, preuve.text
    assert preuve.json()["verdict"] == "VALIDE"

    fin = client.post(
        f"/api/v1/formations/demandes/{demande['id']}/unites/{deck_id}/terminer",
        headers=entetes,
    )
    assert fin.status_code == 200, fin.text
    unite = next(item for item in fin.json()["units"] if item["unitId"] == deck_id)
    assert unite["status"] == "DONE"


def test_unite_refusee_si_la_maitrise_est_sous_le_seuil(session) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = connexion()
    demande = demander(entetes, "INTERACTIVE")
    demarrer(demande, entetes, entetes_manager())
    deck_id = decks(demande, entetes)[0]["id"]
    deposer_reponses(demande, deck_id, reponses_fausses(session, demande, deck_id), entetes)
    client.post(
        f"/api/v1/formations/demandes/{demande['id']}/preuves",
        json=preuve_de_deck(session, demande, deck_id),
        headers=entetes,
    )

    fin = client.post(
        f"/api/v1/formations/demandes/{demande['id']}/unites/{deck_id}/terminer",
        headers=entetes,
    )

    assert fin.status_code == 409
    assert "maîtrise" in fin.json()["detail"].lower()


def test_le_client_ne_peut_pas_falsifier_une_reponse_juste(session) -> None:
    """Le client déclare tout juste : le serveur ne le croit pas."""
    seed(session, MOT_DE_PASSE)
    entetes = connexion()
    demande = demander(entetes, "INTERACTIVE")
    demarrer(demande, entetes, entetes_manager())
    deck_id = decks(demande, entetes)[0]["id"]
    deposer_reponses(demande, deck_id, reponses_fausses(session, demande, deck_id), entetes)

    # Le collaborateur réécrit sa preuve en annonçant toutes les réponses justes.
    preuve = client.post(
        f"/api/v1/formations/demandes/{demande['id']}/preuves",
        json=preuve_de_deck(session, demande, deck_id),
        headers=entetes,
    )

    assert preuve.status_code == 200, preuve.text
    assert preuve.json()["verdict"] == "INCOMPLET"
    assert preuve.json()["verified"] is False


# --- La brique de correction, seule -----------------------------------------


def _contenu_de_test() -> dict[str, Any]:
    return {
        "format": "INTERACTIVE",
        "drillSets": [
            {
                "id": "deck-1",
                "masteryThreshold": 75,
                "drills": [
                    {
                        "id": "q1",
                        "prompt": "Question à choix unique",
                        "options": ["a", "b"],
                        "correctIndexes": [1],
                        "explanation": "La bonne réponse est la seconde.",
                    },
                    {
                        "id": "q2",
                        "prompt": "Question à choix multiples",
                        "options": ["a", "b", "c"],
                        "correctIndexes": [0, 2],
                        "explanation": "Deux options attendues.",
                    },
                    {
                        "id": "q3",
                        "prompt": "Question libre",
                        "options": ["Réponse libre"],
                        "correctIndexes": [],
                        "explanation": "Corrigée par l’agent, pas automatiquement.",
                    },
                ],
            }
        ],
    }


def test_sans_bareme_retire_la_correction_sans_toucher_le_reste() -> None:
    contenu = _contenu_de_test()

    public = drill_scoring.sans_bareme(contenu)

    question = public["drillSets"][0]["drills"][0]
    assert "correctIndexes" not in question
    assert "explanation" not in question
    assert question["prompt"] == "Question à choix unique"
    assert question["options"] == ["a", "b"]
    # Le curriculum d'origine n'est pas modifié : le serveur garde son barème.
    assert contenu["drillSets"][0]["drills"][0]["correctIndexes"] == [1]


def test_score_deck_ignore_les_questions_libres_dans_la_maitrise() -> None:
    verdict = drill_scoring.score_deck(
        _contenu_de_test(), "deck-1", {"q1": [1], "q2": [0, 2], "q3": [0]}
    )

    assert verdict.total == 2
    assert verdict.answered == 2
    assert verdict.score == 100
    assert verdict.passed is True
    libre = next(resultat for resultat in verdict.results if resultat.id == "q3")
    assert libre.gradable is False
    assert libre.correct is False


def test_score_deck_exige_toutes_les_reponses_corrigibles() -> None:
    verdict = drill_scoring.score_deck(_contenu_de_test(), "deck-1", {"q1": [1]})

    assert verdict.total == 2
    assert verdict.answered == 1
    assert verdict.score == 50
    assert verdict.passed is False


def test_score_deck_refuse_un_reponse_partielle() -> None:
    verdict = drill_scoring.score_deck(_contenu_de_test(), "deck-1", {"q1": [0, 1]})

    assert verdict.score == 0
    assert verdict.passed is False


def test_score_deck_leve_une_erreur_sur_un_deck_inconnu() -> None:
    try:
        drill_scoring.score_deck(_contenu_de_test(), "deck-inexistant", {})
    except drill_scoring.DeckIntrouvable:
        return
    raise AssertionError("un deck inconnu doit être refusé")
