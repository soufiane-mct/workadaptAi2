"""Formation côté serveur : curriculum, validation, progression et preuves.

Le serveur est l'autorité : le parcours est généré avant la décision du
superviseur, une unité n'est terminée que si sa preuve est vérifiée, le temps
crédité est la durée du curriculum et l'écart n'est jamais clos par la seule
formation.
"""

from datetime import UTC, datetime
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.db.seed import EMPLOYEE_ID, seed
from app.main import app
from app.models import (
    AgentJob,
    CollectionEvent,
    Evidence,
    Notification,
    Program,
    Skill,
    SkillEstimate,
    SkillGap,
    StepEvidence,
    TrainingProgress,
    TrainingRequest,
)
from app.models.enums import (
    CollectionSource,
    GapLifecycle,
    TrainingRequestStatus,
)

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


def connexion(email: str = "soufiane.mechta@workadapt.demo") -> dict[str, str]:
    reponse = client.post("/api/v1/auth/login", json={"email": email, "password": MOT_DE_PASSE})
    assert reponse.status_code == 200, reponse.text
    return {"Authorization": f"Bearer {reponse.json()['access_token']}"}


def entetes_employe() -> dict[str, str]:
    return connexion()


def entetes_manager() -> dict[str, str]:
    return connexion("ahmed.elfellah@workadapt.demo")


def ecart(entetes: dict[str, str], code: str = "docker") -> str:
    """Identifiant de l'écart d'une compétence du collaborateur connecté."""
    reponse = client.get("/api/v1/profil/ecarts", headers=entetes)
    assert reponse.status_code == 200, reponse.text
    for item in reponse.json():
        if item["skill_code"] == code:
            return str(item["id"])
    raise AssertionError(f"écart {code} introuvable")


def demander(entetes: dict[str, str], format: str = "PRACTICAL", gap: str | None = None) -> dict:
    """Demande un parcours pour l'écart Docker."""
    reponse = client.post(
        "/api/v1/formations/demandes",
        json={
            "gap_id": gap or ecart(entetes),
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


def unites(demande: dict, entetes: dict[str, str]) -> list[dict]:
    """Unités réelles du parcours, lues dans le curriculum du serveur."""
    contenu = programme(demande, entetes)["content"]
    cles = {
        "MULTIMEDIA": "episodes",
        "INTERACTIVE": "drillSets",
        "PRACTICAL": "labs",
        "PROJECT": "milestones",
        "SIMULATION": "scenarios",
        "AI_TUTORED": "tutorSessions",
        "COLLABORATIVE": "sprints",
    }
    return contenu[cles[contenu["format"]]]


def preuve_solide(unite: dict, minutes: int = 75) -> dict:
    """Preuve complète : actions, critères observés, exécution et restitution."""
    return {
        "unit_id": unite["id"],
        "narrative": (
            "J’ai réalisé l’objectif du lab : la preuve est produite, les décisions "
            "sont justifiées et chaque étape a été documentée avec les commandes "
            "réellement exécutées sur le poste."
        ),
        "duration_minutes": minutes,
        "kind": "COMMANDES",
        "steps": [
            {"label": libelle, "done": True, "detail": "Étape réalisée et documentée."}
            for libelle in unite.get("steps", unite.get("tasks", []))[:3]
        ],
        "criteria": [
            {
                "label": libelle,
                "done": True,
                "detail": "Critère observé sur le résultat obtenu, preuve conservée.",
            }
            for libelle in unite.get("successCriteria", unite.get("criteria", []))[:3]
        ],
        "decisions": [],
        "commands": ["docker build -t demo .", "docker run --rm demo"],
        "outputs": [
            "Successfully built 4f2a1b0c9d8e",
            "conteneur démarré et_ctrl vérifié",
        ],
    }


def valider_unites(demande: dict, entetes: dict[str, str]) -> list[dict]:
    """Dépose et fait valider chaque unité du parcours."""
    for unite in unites(demande, entetes):
        reponse = client.post(
            f"/api/v1/formations/demandes/{demande['id']}/preuves",
            json=preuve_solide(unite),
            headers=entetes,
        )
        assert reponse.status_code == 200, reponse.text
        assert reponse.json()["verdict"] == "VALIDE", reponse.text
    return unites(demande, entetes)


# --- Génération du curriculum ----------------------------------------------


def test_demande_genere_le_parcours_avant_la_validation(session) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = entetes_employe()

    demande = demander(entetes)

    assert demande["status"] == "PENDING"
    assert demande["format"] == "PRACTICAL"
    assert demande["skill_code"] == "docker"
    assert demande["estimated_hours"] > 0

    programme_lu = programme(demande, entetes)
    assert programme_lu["content"]["title"]
    assert len(programme_lu["content"]["objectives"]) >= 3
    assert programme_lu["content"]["studyPlan"]


def test_sept_formats_produisent_des_parcours_distincts(session) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = entetes_employe()
    manager = entetes_manager()
    titres: set[str] = set()
    identifiants: set[str] = set()
    volumes: set[int] = set()

    for format in FORMATS:
        demande = demander(entetes, format)
        contenu = programme(demande, entetes)["content"]
        assert contenu["format"] == format
        titres.add(contenu["title"])
        identifiants.add(contenu["id"])
        volumes.add(len(unites(demande, entetes)))
        assert contenu["summary"]
        assert contenu["completion"]["evidenceLabel"]
        # La demande est close : l'écart peut accueillir un autre parcours.
        client.post(
            f"/api/v1/formations/demandes/{demande['id']}/decision",
            json={"decision": "REJECT", "note": "Format de test."},
            headers=manager,
        )

    assert len(titres) == 7
    assert len(identifiants) == 7
    assert len(volumes) >= 3


def test_seuil_de_reussite_stocke_par_programme(session) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = entetes_employe()

    demande = demander(entetes)

    programme_lu = programme(demande, entetes)
    assert programme_lu["pass_score"] == 75
    assert programme_lu["completion"]["passScore"] == 75

    stocke = session.scalar(select(Program).where(Program.request_id == UUID(demande["id"])))
    assert stocke is not None
    assert stocke.pass_score == 75


def test_duree_du_parcours_egale_la_somme_des_unites(session) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = entetes_employe()

    demande = demander(entetes)
    contenu = programme(demande, entetes)["content"]

    total = sum(unite["estimatedMinutes"] for unite in unites(demande, entetes))
    assert programme(demande, entetes)["duration_minutes"] == total
    assert contenu["estimatedHours"] == round(total / 60, 1)


def test_demande_refusee_sur_un_ecart_inconnu(session) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = entetes_employe()

    reponse = client.post(
        "/api/v1/formations/demandes",
        json={
            "gap_id": "00000000-0000-0000-0000-000000000000",
            "format": "PRACTICAL",
        },
        headers=entetes,
    )

    assert reponse.status_code == 404
    assert "écart" in reponse.json()["detail"].lower()


def test_demande_refusee_si_un_parcours_est_deja_actif(session) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = entetes_employe()
    demander(entetes)

    reponse = client.post(
        "/api/v1/formations/demandes",
        json={"gap_id": ecart(entetes), "format": "PRACTICAL"},
        headers=entetes,
    )

    assert reponse.status_code == 409
    assert "déjà en cours" in reponse.json()["detail"]


def test_espace_formation_reserve_aux_collaborateurs(session) -> None:
    seed(session, MOT_DE_PASSE)

    reponse = client.get("/api/v1/formations/demandes", headers=entetes_manager())

    assert reponse.status_code == 403


# --- Décision du superviseur ----------------------------------------------


def test_approbation_reservee_au_superviseur(session) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = entetes_employe()
    demande = demander(entetes)

    par_employe = client.post(
        f"/api/v1/formations/demandes/{demande['id']}/decision",
        json={"decision": "APPROVE", "note": "Validé."},
        headers=entetes,
    )
    par_rh = client.post(
        f"/api/v1/formations/demandes/{demande['id']}/decision",
        json={"decision": "APPROVE", "note": "Validé."},
        headers=connexion("kawtar.souiyah@workadapt.demo"),
    )

    assert par_employe.status_code == 403
    assert par_rh.status_code == 403
    assert "rôle" in par_employe.json()["detail"].lower()


def test_superviseur_approuve_et_le_collaborateur_demarre(session) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = entetes_employe()
    demande = demander(entetes)

    decision = client.post(
        f"/api/v1/formations/demandes/{demande['id']}/decision",
        json={"decision": "APPROVE", "note": "Curriculum complet, parcours validé."},
        headers=entetes_manager(),
    )
    assert decision.status_code == 200
    assert decision.json()["status"] == "APPROVED"
    assert decision.json()["decided_at"] is not None

    demarrage = client.post(
        f"/api/v1/formations/demandes/{demande['id']}/demarrer", headers=entetes
    )
    assert demarrage.status_code == 200
    corps = demarrage.json()
    assert corps["percent"] == 0
    assert corps["units"][0]["status"] == "AVAILABLE"
    assert corps["units"][1]["status"] == "LOCKED"


def test_modification_du_superviseur_est_reelle(session) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = entetes_employe()
    demande = demander(entetes)
    avant = programme(demande, entetes)
    a_retirer = [unite["id"] for unite in unites(demande, entetes)[:2]]

    reponse = client.post(
        f"/api/v1/formations/demandes/{demande['id']}/decision",
        json={
            "decision": "CHANGES",
            "note": "Parcours trop long pour le poste.",
            "removed_unit_ids": a_retirer,
            "adjusted_hours": 8,
        },
        headers=entetes_manager(),
    )

    assert reponse.status_code == 200
    assert reponse.json()["status"] == "CHANGES_REQUESTED"
    apres = programme(demande, entetes)
    assert len(unites(demande, entetes)) == len(avant["content"]["labs"]) - 2
    assert apres["completion"]["requiredUnits"] == len(unites(demande, entetes))
    assert apres["duration_minutes"] == 8 * 60
    assert apres["version"] == 2


def test_rejet_exige_un_motif_et_rouvre_l_ecart(session) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = entetes_employe()
    demande = demander(entetes)
    identifiant_ecart = UUID(demande["gap_id"])

    sans_motif = client.post(
        f"/api/v1/formations/demandes/{demande['id']}/decision",
        json={"decision": "REJECT", "note": "   "},
        headers=entetes_manager(),
    )
    assert sans_motif.status_code == 409

    avec_motif = client.post(
        f"/api/v1/formations/demandes/{demande['id']}/decision",
        json={"decision": "REJECT", "note": "Format inadapté à ce poste."},
        headers=entetes_manager(),
    )
    assert avec_motif.status_code == 200
    assert avec_motif.json()["status"] == "REJECTED"

    session.expire_all()
    gap = session.get(SkillGap, identifiant_ecart)
    assert gap is not None
    assert gap.status == GapLifecycle.NOUVEAU


def test_modification_qui_retire_toutes_les_unites_est_refusee(session) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = entetes_employe()
    demande = demander(entetes)

    reponse = client.post(
        f"/api/v1/formations/demandes/{demande['id']}/decision",
        json={
            "decision": "CHANGES",
            "note": "Parcours vide.",
            "removed_unit_ids": [unite["id"] for unite in unites(demande, entetes)],
        },
        headers=entetes_manager(),
    )

    assert reponse.status_code == 409
    session.expire_all()
    stocke = session.get(TrainingRequest, UUID(demande["id"]))
    assert stocke is not None
    assert stocke.status == TrainingRequestStatus.PENDING


def test_une_nouvelle_tentative_est_possible_apres_un_rejet(session) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = entetes_employe()
    demande = demander(entetes)
    client.post(
        f"/api/v1/formations/demandes/{demande['id']}/decision",
        json={"decision": "REJECT", "note": "Format inadapté."},
        headers=entetes_manager(),
    )

    seconde = demander(entetes, "SIMULATION")

    assert seconde["id"] != demande["id"]
    assert seconde["gap_id"] == demande["gap_id"]
    assert seconde["status"] == "PENDING"


# --- Preuves et progression -------------------------------------------------


def test_unite_non_terminee_sans_preuve_validee(session) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = entetes_employe()
    demande = demander(entetes)
    client.post(
        f"/api/v1/formations/demandes/{demande['id']}/decision",
        json={"decision": "APPROVE", "note": "Validé."},
        headers=entetes_manager(),
    )
    client.post(f"/api/v1/formations/demandes/{demande['id']}/demarrer", headers=entetes)
    premiere = unites(demande, entetes)[0]

    reponse = client.post(
        f"/api/v1/formations/demandes/{demande['id']}/unites/{premiere['id']}/terminer",
        headers=entetes,
    )

    assert reponse.status_code == 409
    assert "preuve" in reponse.json()["detail"].lower()


def test_preuve_superficielle_est_refusee(session) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = entetes_employe()
    demande = demander(entetes)
    client.post(
        f"/api/v1/formations/demandes/{demande['id']}/decision",
        json={"decision": "APPROVE", "note": "Validé."},
        headers=entetes_manager(),
    )
    client.post(f"/api/v1/formations/demandes/{demande['id']}/demarrer", headers=entetes)
    premiere = unites(demande, entetes)[0]

    reponse = client.post(
        f"/api/v1/formations/demandes/{demande['id']}/preuves",
        json={
            "unit_id": premiere["id"],
            "narrative": "",
            "duration_minutes": premiere["estimatedMinutes"],
            "kind": "CRITERIA",
            "steps": [{"label": "Étape", "done": True}],
            "criteria": [{"label": "Critère", "done": True}],
        },
        headers=entetes,
    )

    assert reponse.status_code == 200
    corps = reponse.json()
    assert corps["verdict"] == "REJETE"
    assert corps["verified"] is False
    assert corps["gaps"]


def test_preuve_solide_valide_l_etape(session) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = entetes_employe()
    demande = demander(entetes)
    client.post(
        f"/api/v1/formations/demandes/{demande['id']}/decision",
        json={"decision": "APPROVE", "note": "Validé."},
        headers=entetes_manager(),
    )
    client.post(f"/api/v1/formations/demandes/{demande['id']}/demarrer", headers=entetes)
    premiere = unites(demande, entetes)[0]

    reponse = client.post(
        f"/api/v1/formations/demandes/{demande['id']}/preuves",
        json=preuve_solide(premiere),
        headers=entetes,
    )

    assert reponse.status_code == 200
    corps = reponse.json()
    assert corps["verdict"] == "VALIDE"
    assert corps["verified"] is True
    assert corps["score"] >= 70
    assert corps["feedback"]


def test_deux_preuves_identiques_restent_deux_evenements(session) -> None:
    """Rejouer la même preuve ne viole pas l'unicité de la collecte."""
    seed(session, MOT_DE_PASSE)
    entetes = entetes_employe()
    demande = demander(entetes)
    client.post(
        f"/api/v1/formations/demandes/{demande['id']}/decision",
        json={"decision": "APPROVE", "note": "Validé."},
        headers=entetes_manager(),
    )
    client.post(f"/api/v1/formations/demandes/{demande['id']}/demarrer", headers=entetes)
    premiere = unites(demande, entetes)[0]

    for _ in range(2):
        reponse = client.post(
            f"/api/v1/formations/demandes/{demande['id']}/preuves",
            json=preuve_solide(premiere),
            headers=entetes,
        )
        assert reponse.status_code == 200, reponse.text

    session.expire_all()
    evenements = session.scalars(
        select(CollectionEvent).where(CollectionEvent.source == CollectionSource.TRAINING_STEP)
    ).all()
    assert len(evenements) == 2
    assert len({evenement.event_id for evenement in evenements}) == 2


def test_le_temps_credite_est_la_duree_du_curriculum(session) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = entetes_employe()
    demande = demander(entetes)
    client.post(
        f"/api/v1/formations/demandes/{demande['id']}/decision",
        json={"decision": "APPROVE", "note": "Validé."},
        headers=entetes_manager(),
    )
    client.post(f"/api/v1/formations/demandes/{demande['id']}/demarrer", headers=entetes)
    premiere = unites(demande, entetes)[0]

    client.post(
        f"/api/v1/formations/demandes/{demande['id']}/preuves",
        json=preuve_solide(premiere),
        headers=entetes,
    )
    reponse = client.post(
        f"/api/v1/formations/demandes/{demande['id']}/unites/{premiere['id']}/terminer",
        headers=entetes,
    )

    assert reponse.status_code == 200
    corps = reponse.json()
    premiere_unite = corps["units"][0]
    assert premiere_unite["status"] == "DONE"
    assert premiere_unite["minutesSpent"] == premiere["estimatedMinutes"]
    assert corps["units"][1]["status"] == "AVAILABLE"


def test_les_notes_libres_sont_conservees_par_le_serveur(session) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = entetes_employe()
    demande = demander(entetes)
    client.post(
        f"/api/v1/formations/demandes/{demande['id']}/decision",
        json={"decision": "APPROVE", "note": "Validé."},
        headers=entetes_manager(),
    )
    client.post(f"/api/v1/formations/demandes/{demande['id']}/demarrer", headers=entetes)
    premiere = unites(demande, entetes)[0]

    reponse = client.put(
        f"/api/v1/formations/demandes/{demande['id']}/unites/{premiere['id']}/notes",
        json={"notes": "Le cache npm reste froid : revérifier l’ordre des COPY."},
        headers=entetes,
    )

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["units"][0]["notes"] == (
        "Le cache npm reste froid : revérifier l’ordre des COPY."
    )

    # Les notes relisent à la prochaine ouverture du parcours.
    relecture = client.get(
        f"/api/v1/formations/demandes/{demande['id']}/progression", headers=entetes
    )
    assert relecture.status_code == 200, relecture.text
    assert relecture.json()["units"][0]["notes"] == (
        "Le cache npm reste froid : revérifier l’ordre des COPY."
    )


def test_les_notes_libres_sont_reservees_a_leur_collaborateur(session) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = entetes_employe()
    demande = demander(entetes)
    client.post(
        f"/api/v1/formations/demandes/{demande['id']}/decision",
        json={"decision": "APPROVE", "note": "Validé."},
        headers=entetes_manager(),
    )
    client.post(f"/api/v1/formations/demandes/{demande['id']}/demarrer", headers=entetes)
    premiere = unites(demande, entetes)[0]

    reponse = client.put(
        f"/api/v1/formations/demandes/{demande['id']}/unites/{premiere['id']}/notes",
        json={"notes": "Note d'un autre compte."},
        headers=entetes_manager(),
    )

    assert reponse.status_code == 403, reponse.text


def test_une_demande_appartient_a_un_seul_collaborateur(session, valider) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = entetes_employe()
    demande = demander(entetes)

    inscription = client.post(
        "/api/v1/auth/register",
        json={
            "email": "yanis.benali@workadapt.demo",
            "password": MOT_DE_PASSE_INSCRIPTION,
            "first_name": "Yanis",
            "last_name": "Benali",
            "role": "EMPLOYEE",
        },
    )
    valider("yanis.benali@workadapt.demo")
    jeton = inscription.json()["access_token"]
    entetes_autre = {"Authorization": f"Bearer {jeton}"}

    lecture = client.get(f"/api/v1/formations/demandes/{demande['id']}", headers=entetes_autre)
    demarrage = client.post(
        f"/api/v1/formations/demandes/{demande['id']}/demarrer", headers=entetes_autre
    )

    assert lecture.status_code == 403
    assert demarrage.status_code == 403
    assert client.get("/api/v1/formations/demandes", headers=entetes_autre).json() == []


# --- Boucle complète --------------------------------------------------------


def test_parcours_complet_cloture_et_reinjecte_la_collecte(session) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = entetes_employe()
    demande = demander(entetes)
    client.post(
        f"/api/v1/formations/demandes/{demande['id']}/decision",
        json={"decision": "APPROVE", "note": "Curriculum validé."},
        headers=entetes_manager(),
    )
    client.post(f"/api/v1/formations/demandes/{demande['id']}/demarrer", headers=entetes)
    toutes = valider_unites(demande, entetes)

    for unite in toutes:
        reponse = client.post(
            f"/api/v1/formations/demandes/{demande['id']}/unites/{unite['id']}/terminer",
            headers=entetes,
        )
        assert reponse.status_code == 200, reponse.text

    avant_cloture = client.post(
        f"/api/v1/formations/demandes/{demande['id']}/cloturer", headers=entetes
    )
    assert avant_cloture.status_code == 409
    assert "preuve de fin" in avant_cloture.json()["detail"].lower()

    preuve_fin = client.post(
        f"/api/v1/formations/demandes/{demande['id']}/preuve-fin",
        json={
            "proof": (
                "Le dossier de synthèse est rédigé, la carte conceptuelle est "
                "jointe et la restitution orale a été réalisée."
            )
        },
        headers=entetes,
    )
    assert preuve_fin.status_code == 200

    cloture = client.post(f"/api/v1/formations/demandes/{demande['id']}/cloturer", headers=entetes)
    assert cloture.status_code == 200
    assert cloture.json()["status"] == "COMPLETED"

    session.expire_all()
    evenement = session.scalar(
        select(CollectionEvent).where(CollectionEvent.event_id == f"tc-{demande['id']}")
    )
    assert evenement is not None
    assert evenement.source == CollectionSource.TRAINING_COMPLETION
    assert evenement.observed is True
    assert evenement.skill_codes == ["docker"]

    preuve = session.scalar(
        select(Evidence).where(Evidence.source == CollectionSource.TRAINING_COMPLETION)
    )
    assert preuve is not None

    notification = session.scalar(
        select(Notification).where(Notification.type == "TRAINING_COMPLETED")
    )
    assert notification is not None


def test_la_reinjection_est_visible_dans_le_fil_de_collecte(session) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = entetes_employe()
    demande = demander(entetes)
    client.post(
        f"/api/v1/formations/demandes/{demande['id']}/decision",
        json={"decision": "APPROVE", "note": "Curriculum validé."},
        headers=entetes_manager(),
    )
    client.post(f"/api/v1/formations/demandes/{demande['id']}/demarrer", headers=entetes)
    premiere = unites(demande, entetes)[0]
    client.post(
        f"/api/v1/formations/demandes/{demande['id']}/preuves",
        json=preuve_solide(premiere),
        headers=entetes,
    )

    fil = client.get("/api/v1/collecte/evenements", headers=entetes)
    assert fil.status_code == 200
    sources = [item["source"] for item in fil.json()]
    assert "TRAINING_STEP" in sources
    etape = next(item for item in fil.json() if item["source"] == "TRAINING_STEP")
    assert etape["type"] == "STEP_VERIFICATION"
    assert etape["observed"] is True
    assert etape["label"].startswith("Étape validée")
    assert 0 < etape["confidence"] <= 1


def test_la_formation_ne_clot_pas_l_ecart(session) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = entetes_employe()
    demande = demander(entetes)
    identifiant_ecart = UUID(demande["gap_id"])
    client.post(
        f"/api/v1/formations/demandes/{demande['id']}/decision",
        json={"decision": "APPROVE", "note": "Curriculum validé."},
        headers=entetes_manager(),
    )
    client.post(f"/api/v1/formations/demandes/{demande['id']}/demarrer", headers=entetes)
    for unite in valider_unites(demande, entetes):
        client.post(
            f"/api/v1/formations/demandes/{demande['id']}/unites/{unite['id']}/terminer",
            headers=entetes,
        )
    client.post(
        f"/api/v1/formations/demandes/{demande['id']}/preuve-fin",
        json={
            "proof": (
                "Résultat d’exécution produit, journal des commandes et décisions joint au dossier."
            )
        },
        headers=entetes,
    )
    client.post(f"/api/v1/formations/demandes/{demande['id']}/cloturer", headers=entetes)

    session.expire_all()
    gap = session.get(SkillGap, identifiant_ecart)
    assert gap is not None
    assert gap.status == GapLifecycle.PARTIELLEMENT_RESOLU
    assert gap.current_level == 66
    assert gap.gap == 14
    assert gap.resolved_at is None

    skill = session.scalar(select(Skill).where(Skill.code == "docker"))
    estimation = session.scalar(
        select(SkillEstimate).where(
            SkillEstimate.employee_id == EMPLOYEE_ID,
            SkillEstimate.skill_id == skill.id,
        )
    )
    assert estimation is not None
    assert estimation.level == 66


def test_le_temps_credite_total_egale_la_duree_du_parcours(session) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = entetes_employe()
    demande = demander(entetes)
    client.post(
        f"/api/v1/formations/demandes/{demande['id']}/decision",
        json={"decision": "APPROVE", "note": "Curriculum validé."},
        headers=entetes_manager(),
    )
    client.post(f"/api/v1/formations/demandes/{demande['id']}/demarrer", headers=entetes)
    toutes = valider_unites(demande, entetes)
    for unite in toutes:
        client.post(
            f"/api/v1/formations/demandes/{demande['id']}/unites/{unite['id']}/terminer",
            headers=entetes,
        )

    session.expire_all()
    progress = session.scalar(
        select(TrainingProgress).where(TrainingProgress.request_id == UUID(demande["id"]))
    )
    assert progress is not None
    total = sum(int(item["minutesSpent"]) for item in progress.units)
    assert total == programme(demande, entetes)["duration_minutes"]
    assert progress.percent == 100


def test_les_preuves_sont_tracees_dans_l_audit_et_la_collecte(session) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = entetes_employe()
    demande = demander(entetes)
    client.post(
        f"/api/v1/formations/demandes/{demande['id']}/decision",
        json={"decision": "APPROVE", "note": "Curriculum validé."},
        headers=entetes_manager(),
    )
    client.post(f"/api/v1/formations/demandes/{demande['id']}/demarrer", headers=entetes)
    premiere = unites(demande, entetes)[0]
    client.post(
        f"/api/v1/formations/demandes/{demande['id']}/preuves",
        json=preuve_solide(premiere),
        headers=entetes,
    )

    session.expire_all()
    preuves = session.scalars(select(StepEvidence)).all()
    assert len(preuves) == 1
    assert preuves[0].verified is True

    evenements = session.scalars(
        select(CollectionEvent).where(CollectionEvent.source == CollectionSource.TRAINING_STEP)
    ).all()
    assert len(evenements) == 1
    assert evenements[0].skill_codes == []


def test_les_preuves_ne_sont_visibles_que_par_leur_auteur(session, valider) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = entetes_employe()
    demande = demander(entetes)

    inscription = client.post(
        "/api/v1/auth/register",
        json={
            "email": "yanis.benali@workadapt.demo",
            "password": MOT_DE_PASSE_INSCRIPTION,
            "first_name": "Yanis",
            "last_name": "Benali",
            "role": "EMPLOYEE",
        },
    )
    valider("yanis.benali@workadapt.demo")
    entetes_autre = {"Authorization": f"Bearer {inscription.json()['access_token']}"}

    reponse = client.get(
        f"/api/v1/formations/demandes/{demande['id']}/preuves", headers=entetes_autre
    )

    assert reponse.status_code == 403


def test_le_superviseur_voit_le_curriculum_complet_avant_de_decider(session) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = entetes_employe()
    demande = demander(entetes)

    validations = client.get("/api/v1/formations/validations", headers=entetes_manager())
    assert validations.status_code == 200
    # La demande du test figure parmi les validations à rendre ; le jeu de
    # démonstration peut en contenir d'autres.
    assert any(item["id"] == demande["id"] for item in validations.json())

    detail = client.get(
        f"/api/v1/formations/demandes/{demande['id']}/programme",
        headers=entetes_manager(),
    )
    assert detail.status_code == 200
    assert detail.json()["content"]["completion"]["requiredUnits"] >= 4


def test_le_nombre_de_demandes_et_de_preuves_est_coherent(session) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = entetes_employe()
    avant = session.scalar(select(func.count()).select_from(TrainingRequest))
    demande = demander(entetes)

    session.expire_all()
    # Une seule demande est ajoutée : celle du test.
    assert session.scalar(select(func.count()).select_from(TrainingRequest)) == (avant or 0) + 1
    programmes = session.scalars(select(Program).where(Program.request_id == UUID(demande["id"])))
    assert len(list(programmes)) == 1
    progressions = session.scalars(
        select(TrainingProgress).where(TrainingProgress.request_id == UUID(demande["id"]))
    )
    assert len(list(progressions)) == 1
    assert session.scalar(select(func.count()).select_from(StepEvidence)) == 0


def test_les_demandes_sont_horodatees(session) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = entetes_employe()

    demande = demander(entetes)

    assert demande["requested_at"]
    horodatage = datetime.fromisoformat(demande["requested_at"].replace("Z", "+00:00"))
    assert horodatage.tzinfo is not None
    assert (horodatage - datetime.now(UTC)).total_seconds() < 300


# --- Curriculum composé par un agent ----------------------------------------


def _composer(session, request_id: UUID) -> None:
    """Compose le parcours de la demande avec un plan d'agent valide.

    Le plan est produit par le **service de domaine** : c'est exactement le
    chemin qu'emprunte l'agent après le passage du worker.
    """
    from app.models import AgentJob, AgentRun
    from app.models.enums import AgentJobStatus, AgentRunStatus
    from app.services import curriculum, training

    programme_lu = session.scalar(select(Program).where(Program.request_id == request_id))
    assert programme_lu is not None
    ancres = curriculum.ancres_du_programme(dict(programme_lu.content))
    plan = {
        "titre": "Parcours composé pour ce poste",
        "resume": "Un parcours composé pour ce collaborateur et cet écart de niveau.",
        "objectifs": [
            "Maîtriser les gestes du quotidien",
            "Savoir expliquer ses choix",
        ],
        "unites": [
            {
                "ancre": ancre.id,
                "titre": f"{ancre.titre} — appliqué au poste",
                "objectif": f"Être capable de réaliser {ancre.titre} sans aide.",
                "minutes": ancre.minutes,
                "raison": (
                    "Cette unité correspond directement à l'écart de niveau observé sur ce poste."
                ),
            }
            for ancre in ancres
        ],
    }
    job = AgentJob(
        agent_name="trainer",
        employee_id=EMPLOYEE_ID,
        dedup_key=uuid4().hex,
        payload={"kind": "programme"},
        status=AgentJobStatus.SUCCEEDED,
    )
    session.add(job)
    session.flush()
    run = AgentRun(
        job_id=job.id,
        agent_name="trainer",
        model="openai/gpt-oss-120b",
        prompt_version=1,
        prompt_sha256="0" * 64,
        input_sha256="1" * 64,
        tokens_in=1200,
        tokens_out=640,
        cost_usd=0.0012,
        latency_ms=1850,
        status=AgentRunStatus.SUCCEEDED,
    )
    session.add(run)
    session.flush()
    training.appliquer_plan(session, request_id=request_id, plan=plan, run_id=run.id)
    session.commit()


def test_origine_du_parcours_est_deterministe_par_defaut(session) -> None:
    """Un parcours écrit par les règles du serveur le dit."""
    seed(session, MOT_DE_PASSE)
    entetes = entetes_employe()
    demande = demander(entetes)

    reponse = client.get(
        f"/api/v1/formations/demandes/{demande['id']}/programme/origine",
        headers=entetes,
    )

    assert reponse.status_code == 200, reponse.text
    origine = reponse.json()
    assert origine["origin"] == "DETERMINISTE"
    assert origine["generator_run_id"] is None
    assert "règles du serveur" in origine["libelle"]


def test_regeneration_refusee_sans_consentement_ia(session) -> None:
    """Le transfert IA est un accord distinct : son absence bloque la route."""
    seed(session, MOT_DE_PASSE)
    entetes = entetes_employe()
    demande = demander(entetes)

    reponse = client.post(
        f"/api/v1/formations/demandes/{demande['id']}/programme/regenerer",
        headers=entetes,
    )

    assert reponse.status_code == 409, reponse.text
    detail = reponse.json()["detail"]
    assert "Groq" in detail
    assert "hors UE" in detail


def _accorder_transfert_ia(entetes: dict[str, str]) -> None:
    """Accorde l'accord distinct de transfert vers le fournisseur IA."""
    reponse = client.put(
        "/api/v1/profil/consentements",
        json={"ai_transfer": True},
        headers=entetes,
    )
    assert reponse.status_code == 200, reponse.text


def test_regeneration_en_organisation_synthetique_depose_une_charge_synthetique(
    session,
) -> None:
    """Organisation déclarée synthétique : le travail part sans exiger la ZDR."""
    from app.core.config import settings

    assert settings.llm_allow_real_data is False
    seed(session, MOT_DE_PASSE)
    entetes = entetes_employe()
    _accorder_transfert_ia(entetes)
    demande = demander(entetes)

    reponse = client.post(
        f"/api/v1/formations/demandes/{demande['id']}/programme/regenerer",
        headers=entetes,
    )

    assert reponse.status_code == 202, reponse.text
    session.expire_all()
    travaux = session.scalars(select(AgentJob).where(AgentJob.agent_name == "trainer")).all()
    assert len(travaux) == 1
    assert travaux[0].payload["donnees_reelles"] is False


def test_regeneration_en_organisation_reelle_reste_bloquee_sans_zdr(
    session, monkeypatch
) -> None:
    """Organisation réelle : sans rétention zéro, aucun travail n'est déposé."""
    from app.core.config import settings

    monkeypatch.setattr(settings, "llm_synthetic_organization_slugs", "")
    seed(session, MOT_DE_PASSE)
    entetes = entetes_employe()
    _accorder_transfert_ia(entetes)
    demande = demander(entetes)

    reponse = client.post(
        f"/api/v1/formations/demandes/{demande['id']}/programme/regenerer",
        headers=entetes,
    )

    assert reponse.status_code == 409, reponse.text
    assert "rétention zéro" in reponse.json()["detail"]
    session.expire_all()
    travaux = session.scalars(select(AgentJob).where(AgentJob.agent_name == "trainer")).all()
    assert travaux == []


def test_regeneration_en_organisation_reelle_transmet_une_charge_reelle(
    session, monkeypatch
) -> None:
    """Organisation réelle avec ZDR et accord : la charge est marquée réelle."""
    from app.core.config import settings

    monkeypatch.setattr(settings, "llm_synthetic_organization_slugs", "")
    monkeypatch.setattr(settings, "llm_allow_real_data", True)
    seed(session, MOT_DE_PASSE)
    entetes = entetes_employe()
    _accorder_transfert_ia(entetes)
    demande = demander(entetes)

    reponse = client.post(
        f"/api/v1/formations/demandes/{demande['id']}/programme/regenerer",
        headers=entetes,
    )

    assert reponse.status_code == 202, reponse.text
    session.expire_all()
    travaux = session.scalars(select(AgentJob).where(AgentJob.agent_name == "trainer")).all()
    assert len(travaux) == 1
    assert travaux[0].payload["donnees_reelles"] is True


def test_regeneration_refusee_si_le_parcours_est_engage(session) -> None:
    """Un parcours commencé n'est jamais remplacé : la progression resterait fausse."""
    seed(session, MOT_DE_PASSE)
    entetes = entetes_employe()
    manager = entetes_manager()
    demande = demander(entetes)
    client.post(
        f"/api/v1/formations/demandes/{demande['id']}/decision",
        json={"decision": "APPROVE", "note": "Parcours approuvé."},
        headers=manager,
    )
    client.post(
        f"/api/v1/formations/demandes/{demande['id']}/demarrer",
        headers=entetes,
    )

    reponse = client.post(
        f"/api/v1/formations/demandes/{demande['id']}/programme/regenerer",
        headers=entetes,
    )

    assert reponse.status_code == 409, reponse.text
    assert "recomposable" in reponse.json()["detail"]


def test_le_parcours_compose_par_agent_est_servi_avec_son_origine(session) -> None:
    """Un curriculum composé porte son origine et le modèle qui l'a produit."""
    seed(session, MOT_DE_PASSE)
    entetes = entetes_employe()
    demande = demander(entetes)

    _composer(session, UUID(demande["id"]))

    programme_lu = client.get(
        f"/api/v1/formations/demandes/{demande['id']}/programme",
        headers=entetes,
    )
    assert programme_lu.status_code == 200, programme_lu.text
    assert programme_lu.json()["origin"] == "AGENT"
    assert programme_lu.json()["generator_run_id"] is not None

    origine = client.get(
        f"/api/v1/formations/demandes/{demande['id']}/programme/origine",
        headers=entetes,
    )
    assert origine.status_code == 200, origine.text
    assert origine.json()["origin"] == "AGENT"
    assert origine.json()["model"] == "openai/gpt-oss-120b"
    assert "gpt-oss-120b" in origine.json()["libelle"]


def test_le_parcours_compose_par_agent_reste_jouable(session) -> None:
    """Le parcours généré se termine comme un parcours écrit par le serveur."""
    seed(session, MOT_DE_PASSE)
    entetes = entetes_employe()
    demande = demander(entetes)

    _composer(session, UUID(demande["id"]))

    # Les unités portent toutes une raison, et restent celles du serveur.
    contenu = programme(demande, entetes)["content"]
    for unite in unites(demande, entetes):
        assert unite["reason"]
        assert unite["steps"]

    # Le parcours peut être approuvé, démarré et terminé.
    client.post(
        f"/api/v1/formations/demandes/{demande['id']}/decision",
        json={"decision": "APPROVE", "note": "Curriculum composé, parcours approuvé."},
        headers=entetes_manager(),
    )
    demarrage = client.post(
        f"/api/v1/formations/demandes/{demande['id']}/demarrer",
        headers=entetes,
    )
    assert demarrage.status_code == 200, demarrage.text
    toutes = valider_unites(demande, entetes)
    for unite in toutes:
        reponse = client.post(
            f"/api/v1/formations/demandes/{demande['id']}/unites/{unite['id']}/terminer",
            headers=entetes,
        )
        assert reponse.status_code == 200, reponse.text
    preuve_fin = client.post(
        f"/api/v1/formations/demandes/{demande['id']}/preuve-fin",
        json={
            "proof": (
                "Le dossier de synthèse est rédigé, la carte conceptuelle est "
                "jointe et la restitution orale a été réalisée."
            )
        },
        headers=entetes,
    )
    assert preuve_fin.status_code == 200, preuve_fin.text
    cloture = client.post(f"/api/v1/formations/demandes/{demande['id']}/cloturer", headers=entetes)
    assert cloture.status_code == 200, cloture.text
    assert cloture.json()["status"] == "COMPLETED"
    assert contenu["completion"]["passScore"] == 75
