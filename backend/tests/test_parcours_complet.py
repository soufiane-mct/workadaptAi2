"""Parcours complet, de bout en bout, contre le serveur réel.

Ce test enchaîne la chaîne entière du produit, sans aucun raccourci :

    inscription → validation administrative → déclaration du profil →
    consentement → enregistrement du poste → synchronisation du collecteur →
    analyse → écart → recommandation → validation de l'encadrant →
    formation → évaluation → certificat.

Chaque maillon est vérifié **par le serveur** : ce sont les réponses HTTP et
les lignes écrites en base qui font foi. Aucune donnée n'est injectée à la
main dans l'analyse : les faits analysés proviennent du flux réel du
collecteur, et le niveau final provient d'une évaluation réellement corrigée
par le serveur.
"""

from datetime import UTC, datetime, timedelta
from uuid import UUID

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db.seed import seed
from app.main import app
from app.models import (
    Certificate,
    CollectionEvent,
    Evaluation,
    Evidence,
    SkillGap,
    TrainingRequest,
)
from app.models.enums import GapBasis, SkillSource

client = TestClient(app)

MOT_DE_PASSE = "Demo2026!"
MOT_DE_PASSE_INSCRIPTION = "MotDePasse2026!"
EMAIL_COLLABORATEUR = "parcours.complet@workadapt.demo"
EMAIL_ADMIN = "yassine.berrada@workadapt.demo"
EMAIL_MANAGER = "ahmed.elfellah@workadapt.demo"
POSTE = "poste-parcours-complet"
MAINTENANT = datetime.now(UTC)


# --- Outils du test ---------------------------------------------------------


def connexion(email: str, mot_de_passe: str = MOT_DE_PASSE) -> dict[str, str]:
    reponse = client.post("/api/v1/auth/login", json={"email": email, "password": mot_de_passe})
    assert reponse.status_code == 200, reponse.text
    return {"Authorization": f"Bearer {reponse.json()['access_token']}"}


def entetes_admin() -> dict[str, str]:
    return connexion(EMAIL_ADMIN)


def entetes_manager() -> dict[str, str]:
    return connexion(EMAIL_MANAGER)


def inscription() -> dict[str, str]:
    """Inscrit un collaborateur et renvoie les en-têtes de sa session."""
    reponse = client.post(
        "/api/v1/auth/register",
        json={
            "email": EMAIL_COLLABORATEUR,
            "password": MOT_DE_PASSE_INSCRIPTION,
            "first_name": "Nadia",
            "last_name": "Ferrand",
            "role": "EMPLOYEE",
            "department": "Ingénierie",
            "job_title": "Développeuse",
        },
    )
    assert reponse.status_code == 201, reponse.text
    return {"Authorization": f"Bearer {reponse.json()['access_token']}"}


def valider_le_role_du_collaborateur() -> str:
    """L'administrateur valide le rôle demandé et renvoie l'identifiant métier."""
    admin = entetes_admin()
    file = client.get("/api/v1/admin/comptes/en-attente", headers=admin)
    assert file.status_code == 200, file.text
    contenu = file.json()
    assert contenu["total"] >= 1
    compte = next(item for item in contenu["accounts"] if item["email"] == EMAIL_COLLABORATEUR)
    decision = client.post(f"/api/v1/admin/comptes/{compte['id']}/valider-role", headers=admin)
    assert decision.status_code == 200, decision.text
    assert decision.json()["role_validated"] is True
    return str(decision.json()["employee_id"])


def affecter_un_encadrant() -> None:
    """L'administrateur rattache la collaboratrice à son encadrant direct.

    L'affectation est une décision administrative : sans elle, la
    collaboratrice n'appartient à aucune équipe et son parcours ne peut être
    validé par personne.
    """
    admin = entetes_admin()
    comptes = client.get("/api/v1/admin/comptes", headers=admin)
    assert comptes.status_code == 200, comptes.text
    annuaire = comptes.json()
    encadrant = next(item for item in annuaire if item["email"] == EMAIL_MANAGER)
    collaboratrice = next(item for item in annuaire if item["email"] == EMAIL_COLLABORATEUR)
    reponse = client.put(
        f"/api/v1/admin/comptes/{collaboratrice['id']}/encadrant",
        json={"manager_id": encadrant["id"]},
        headers=admin,
    )
    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["manager_id"] == encadrant["id"]


def collaboratrice_validee() -> tuple[dict[str, str], str]:
    """Inscription, validation, puis rattachement à l'encadrant."""
    inscription()
    employee_id = valider_le_role_du_collaborateur()
    affecter_un_encadrant()
    return connexion(EMAIL_COLLABORATEUR, MOT_DE_PASSE_INSCRIPTION), employee_id


def evenement_collecteur(outil: str, identifiant: str, *, age_jours: int = 0) -> dict:
    """Relevé réel au format v3 du collecteur, sur l'outil observé."""
    moment = MAINTENANT - timedelta(days=age_jours)
    horodatage = moment.isoformat()
    return {
        "event_id": identifiant,
        "source": "workadapt_agent",
        "schema_version": 3,
        "device_id": POSTE,
        "role": {"declared": "general", "inferred": "general", "confidence": 0.6},
        "event_type": "window_activity",
        "event_start": horodatage,
        "event_end": horodatage,
        "timestamp": horodatage,
        "duration_seconds": 42.5,
        "activity_status": "active",
        "app": {
            "name": f"{outil}.exe",
            "pid": 4242,
            "category": "development",
            "tool": outil,
            "vendor": outil,
            "domains": ["development"],
        },
        "document": {"type": "source_code", "extension": "ts"},
        "work_context": {"domains": ["development"], "tasks": ["coding"], "confidence": 0.9},
        "programming_language": "TypeScript",
        "context": {"os": "windows", "screens": 1, "session": "unlocked"},
        "data": {"app": f"{outil}.exe", "title": "", "application_category": "development"},
        "collected_at": horodatage,
    }


def enregistrer_le_poste(entetes: dict[str, str]) -> str:
    """Rattache le poste émetteur et renvoie son jeton de synchronisation."""
    reponse = client.post(
        "/api/v1/collecte/appareils",
        json={"device_id": POSTE, "label": "Poste de Nadia", "platform": "windows"},
        headers=entetes,
    )
    assert reponse.status_code == 201, reponse.text
    return str(reponse.json()["sync_token"])


def autoriser_la_collecte(entetes: dict[str, str]) -> None:
    reponse = client.put(
        "/api/v1/profil/consentements",
        json={"collect": True, "share_with_supervisor": True},
        headers=entetes,
    )
    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["collect"] is True


def synchroniser(jeton_poste: str, evenements: list[dict]) -> dict:
    """Envoie un lot de relevés avec le jeton du poste, comme le collecteur."""
    reponse = client.post(
        "/api/v1/collecte/evenements",
        json={"schema_version": 3, "events": evenements},
        headers={"Authorization": f"Bearer {jeton_poste}"},
    )
    assert reponse.status_code == 200, reponse.text
    return reponse.json()


def competence(entetes: dict[str, str], code: str) -> dict:
    reponse = client.get("/api/v1/profil/competences", headers=entetes)
    assert reponse.status_code == 200, reponse.text
    for item in reponse.json()["skills"]:
        if item["code"] == code:
            return item
    raise AssertionError(f"compétence {code} introuvable")


def ecart(entetes: dict[str, str], code: str) -> dict:
    reponse = client.get("/api/v1/profil/ecarts", headers=entetes)
    assert reponse.status_code == 200, reponse.text
    for item in reponse.json():
        if item["skill_code"] == code:
            return item
    raise AssertionError(f"écart {code} introuvable")


def parcours_de_formation(entetes: dict[str, str], demande: dict) -> None:
    """Déroule le parcours : démarrage, preuves, unités, preuve de fin, clôture."""
    demarrage = client.post(
        f"/api/v1/formations/demandes/{demande['id']}/demarrer", headers=entetes
    )
    assert demarrage.status_code == 200, demarrage.text

    programme = client.get(
        f"/api/v1/formations/demandes/{demande['id']}/programme", headers=entetes
    ).json()
    unites = programme["content"]["labs"]
    assert unites, "le curriculum doit contenir des unités"

    for unite in unites:
        preuve = client.post(
            f"/api/v1/formations/demandes/{demande['id']}/preuves",
            json={
                "unit_id": unite["id"],
                "narrative": (
                    "Objectif du lab atteint : la preuve est produite, les décisions sont "
                    "justifiées et chaque étape a été documentée sur le poste."
                ),
                "duration_minutes": unite["estimatedMinutes"],
                "kind": "COMMANDES",
                "steps": [
                    {"label": libelle, "done": True, "detail": "Étape réalisée et documentée."}
                    for libelle in unite["steps"][:3]
                ],
                "criteria": [
                    {
                        "label": libelle,
                        "done": True,
                        "detail": "Critère observé sur le résultat obtenu, preuve conservée.",
                    }
                    for libelle in unite["successCriteria"][:3]
                ],
                "decisions": [],
                "commands": ["docker build -t demo .", "docker run --rm demo"],
                "outputs": ["Successfully built 4f2a1b0c9d8e", "conteneur démarré"],
            },
            headers=entetes,
        )
        assert preuve.status_code == 200, preuve.text
        assert preuve.json()["verdict"] == "VALIDE", preuve.text

        fin = client.post(
            f"/api/v1/formations/demandes/{demande['id']}/unites/{unite['id']}/terminer",
            headers=entetes,
        )
        assert fin.status_code == 200, fin.text

    preuve_fin = client.post(
        f"/api/v1/formations/demandes/{demande['id']}/preuve-fin",
        json={
            "proof": (
                "Résultat d'exécution produit, journal des commandes et décisions "
                "joint au dossier de fin de parcours."
            )
        },
        headers=entetes,
    )
    assert preuve_fin.status_code == 200, preuve_fin.text

    cloture = client.post(f"/api/v1/formations/demandes/{demande['id']}/cloturer", headers=entetes)
    assert cloture.status_code == 200, cloture.text
    assert cloture.json()["status"] == "COMPLETED"


def reponses_solides(document: dict) -> dict:
    """Réponses parfaites : elles citent les notions réellement attendues."""
    answers: dict[str, object] = {}
    for section in document["sections"]:
        for question in section["questions"]:
            if question["type"] in ("QCM", "TRUE_FALSE", "SCENARIO", "MULTI"):
                answers[question["id"]] = list(question["correctIndexes"])
            else:
                corps = " ".join((question.get("explanation") or "").split())
                answers[question["id"]] = (
                    f"Attendu : {corps}. Cette justification cite les notions attendues "
                    "et s'appuie sur un exemple concret tiré du poste."
                )
    return answers


# --- Le parcours complet ----------------------------------------------------


def test_parcours_complet_jusqu_au_certificat(session) -> None:
    """Toute la chaîne du produit, du compte créé au certificat délivré."""
    seed(session, MOT_DE_PASSE)

    # 1. Inscription : la session s'ouvre, mais le rôle reste en attente.
    entetes = inscription()
    moi = client.get("/api/v1/auth/me", headers=entetes)
    assert moi.status_code == 200, moi.text
    assert moi.json()["role_validated"] is False
    assert client.get("/api/v1/profil", headers=entetes).status_code == 403
    assert client.get("/api/v1/profil/competences", headers=entetes).status_code == 403

    # 2. Validation administrative : le serveur fait foi.
    employee_id = valider_le_role_du_collaborateur()
    assert employee_id.startswith("emp-")
    entetes = connexion(EMAIL_COLLABORATEUR, MOT_DE_PASSE_INSCRIPTION)
    assert client.get("/api/v1/profil/competences", headers=entetes).status_code == 200

    # 3. Rattachement à l'encadrant : l'administrateur décide de l'équipe.
    affecter_un_encadrant()
    file_encadrant = client.get("/api/v1/formations/equipe", headers=entetes_manager())
    assert file_encadrant.status_code == 200

    # 4. Déclaration du profil : Docker est déclaré, pas vérifié.
    maj = client.patch("/api/v1/profil", json={"tools": ["Docker"]}, headers=entetes)
    assert maj.status_code == 200, maj.text
    docker = competence(entetes, "docker")
    assert docker["source"] == "DECLARED"
    assert docker["level"] == 30
    assert docker["confidence"] == 0.5

    ecart_docker = ecart(entetes, "docker")
    assert ecart_docker["basis"] == "VERIFIED"
    assert ecart_docker["current_level"] == 30
    assert ecart_docker["target_level"] == 80
    assert ecart_docker["gap"] == 50
    assert ecart_docker["recommended_formats"], "la recommandation de format est requise"

    # 5. Consentement : la collecte est autorisée explicitement.
    autoriser_la_collecte(entetes)

    # 6. Poste émetteur : il reçoit son jeton de synchronisation.
    jeton_poste = enregistrer_le_poste(entetes)

    # 7. Synchronisation réelle du collecteur : un relevé d'activité Angular.
    rapport = synchroniser(jeton_poste, [evenement_collecteur("Angular", "a" * 64)])
    assert rapport["accepted"] == 1
    assert rapport["rejected"] == 0

    # 8. Analyse : l'exposition ne prouve aucune maîtrise.
    angular = competence(entetes, "angular")
    assert angular["source"] == "EXPOSITION"
    assert angular["level"] is None
    assert angular["evaluated"] is False
    assert angular["last_assessed_at"] is None

    ecart_angular = ecart(entetes, "angular")
    assert ecart_angular["basis"] == "EXPOSITION"
    assert ecart_angular["gap"] == 0
    assert ecart_angular["observed_facts"], "les faits observés sont rendus avec l'écart"
    fait = ecart_angular["observed_facts"][0]
    assert fait["verified"] is False
    assert fait["source"] == "COLLECTOR"
    assert "non évalué" in ecart_angular["inference"]
    assert "preuve de maîtrise" in ecart_angular["inference"]

    # La déclaration n'a pas été dégradée par l'exposition d'une autre compétence.
    docker = competence(entetes, "docker")
    assert docker["source"] == "DECLARED"
    assert docker["level"] == 30

    # 9. Demande de formation : elle porte sur l'écart vérifié.
    demande = client.post(
        "/api/v1/formations/demandes",
        json={
            "gap_id": ecart_docker["id"],
            "format": ecart_docker["recommended_formats"][0],
            "justification": "Combler l'écart Docker constaté sur les gestes du poste.",
        },
        headers=entetes,
    )
    assert demande.status_code == 201, demande.text
    request = demande.json()
    assert request["status"] == "PENDING"
    assert request["skill_code"] == "docker"

    # 10. Validation de l'encadrant : il décide, et le serveur applique.
    decision = client.post(
        f"/api/v1/formations/demandes/{request['id']}/decision",
        json={"decision": "APPROVE", "note": "Parcours validé."},
        headers=entetes_manager(),
    )
    assert decision.status_code == 200, decision.text
    assert decision.json()["status"] == "APPROVED"

    # 11. Formation : le collaborateur produit et fait valider chaque unité.
    parcours_de_formation(entetes, request)

    # 12. Évaluation : l'épreuve s'ouvre après la formation, le serveur corrige.
    epreuve = client.post(
        f"/api/v1/evaluations/demandes/{request['id']}/epreuves",
        json={"method": "KNOWLEDGE_TEST"},
        headers=entetes,
    )
    assert epreuve.status_code == 201, epreuve.text
    # La copie publique ne porte pas le barème : le test lit le document
    # conservé en base, comme le correcteur du serveur.
    stocke = session.get(Evaluation, UUID(epreuve.json()["id"]))
    assert stocke is not None

    remise = client.post(
        f"/api/v1/evaluations/epreuves/{epreuve.json()['id']}/remettre",
        json={"answers": reponses_solides(dict(stocke.document or {}))},
        headers=entetes,
    )
    assert remise.status_code == 200, remise.text
    rapport_correction = remise.json()
    assert rapport_correction["passed"] is True, rapport_correction
    assert rapport_correction["score"] >= rapport_correction["pass_score"]

    finalisation = client.post(
        f"/api/v1/evaluations/epreuves/{epreuve.json()['id']}/finaliser", headers=entetes
    )
    assert finalisation.status_code == 200, finalisation.text
    issue = finalisation.json()
    assert issue["outcome"] == "CERTIFIED"
    assert issue["certificate_id"]

    # 13. Certificat : il n'existe qu'après une réussite.
    certificats = client.get("/api/v1/evaluations/certificats", headers=entetes)
    assert certificats.status_code == 200, certificats.text
    liste = certificats.json()
    assert len(liste) == 1
    certificat = liste[0]
    assert certificat["request_id"] == request["id"]
    assert certificat["skill_label"]
    assert certificat["level_after"] > certificat["level_before"]

    # 14. Le niveau est maintenant certifié et daté : il est affichable.
    docker = competence(entetes, "docker")
    assert docker["source"] == "CERTIFIED"
    assert docker["evaluated"] is True
    assert docker["level"] is not None
    assert docker["level"] >= 30
    assert docker["last_assessed_at"] is not None

    # L'exposition d'Angular n'a toujours produit aucun niveau.
    angular = competence(entetes, "angular")
    assert angular["source"] == "EXPOSITION"
    assert angular["level"] is None

    # 15. La trace est bien celle du serveur : aucun fait injecté à la main.
    evenements = session.scalars(
        select(CollectionEvent).where(CollectionEvent.employee_id == employee_id)
    ).all()
    assert any(evenement.source.value == "COLLECTOR" for evenement in evenements)
    preuves = session.scalars(select(Evidence).where(Evidence.employee_id == employee_id)).all()
    assert preuves
    # Les faits du collecteur ne sont jamais vérifiés ; seuls la formation et
    # l'évaluation produisent des preuves vérifiées.
    from_collecteur = [preuve for preuve in preuves if preuve.source.value == "COLLECTOR"]
    assert from_collecteur
    assert all(not preuve.verified for preuve in from_collecteur)
    assert any(preuve.verified for preuve in preuves)
    certificats_en_base = session.scalars(
        select(Certificate).where(Certificate.employee_id == employee_id)
    ).all()
    assert len(certificats_en_base) == 1


def test_le_parcours_refuse_un_ecart_d_exposition(session) -> None:
    """Une exposition ne justifie aucun parcours : c'est le serveur qui refuse."""
    seed(session, MOT_DE_PASSE)
    entetes, _employee_id = collaboratrice_validee()

    autoriser_la_collecte(entetes)
    jeton_poste = enregistrer_le_poste(entetes)
    synchroniser(jeton_poste, [evenement_collecteur("Angular", "b" * 64)])

    exposition = ecart(entetes, "angular")
    assert exposition["basis"] == "EXPOSITION"

    refus = client.post(
        "/api/v1/formations/demandes",
        json={
            "gap_id": exposition["id"],
            "format": "PRACTICAL",
            "justification": "Tentative de parcours sur une simple exposition.",
        },
        headers=entetes,
    )
    assert refus.status_code == 404, refus.text


def test_un_fait_perime_n_alimente_pas_l_analyse(session) -> None:
    """La fenêtre d'analyse est bornée : un fait hors fenêtre est conservé, pas analysé."""
    seed(session, MOT_DE_PASSE)
    entetes, _employee_id = collaboratrice_validee()

    autoriser_la_collecte(entetes)
    jeton_poste = enregistrer_le_poste(entetes)
    rapport = synchroniser(
        jeton_poste,
        [evenement_collecteur("Angular", "c" * 64, age_jours=120)],
    )
    assert rapport["accepted"] == 1

    # Le relevé brut est conservé : la trace ne disparaît pas.
    fil = client.get("/api/v1/collecte/evenements?jours=365", headers=entetes)
    assert fil.status_code == 200, fil.text
    assert any(evenement["source"] == "COLLECTOR" for evenement in fil.json())

    # Mais il est périmé : aucune exposition n'en découle.
    ecarts = client.get("/api/v1/profil/ecarts", headers=entetes)
    assert ecarts.status_code == 200, ecarts.text
    assert all(item["skill_code"] != "angular" for item in ecarts.json())


def test_le_rejeu_du_lot_ne_cree_aucun_fait_supplementaire(session) -> None:
    """Le rejeu du même lot est dédupliqué : aucun fait n'est compté deux fois."""
    seed(session, MOT_DE_PASSE)
    entetes, _employee_id = collaboratrice_validee()

    autoriser_la_collecte(entetes)
    jeton_poste = enregistrer_le_poste(entetes)
    lot = [evenement_collecteur("Angular", "d" * 64)]

    premier = synchroniser(jeton_poste, lot)
    assert premier["accepted"] == 1
    assert premier["duplicates"] == 0

    second = synchroniser(jeton_poste, lot)
    assert second["accepted"] == 0
    assert second["duplicates"] == 1

    exposition = ecart(entetes, "angular")
    assert len(exposition["observed_facts"]) == 1

    # L'estimation d'exposition n'est jamais réécrite par le rejeu.
    angular = competence(entetes, "angular")
    assert angular["source"] == "EXPOSITION"
    assert angular["level"] is None
    assert angular["confidence"] == 0


def test_le_niveau_declare_n_est_jamais_degrade_par_une_exposition(session) -> None:
    """Une exposition postérieure ne touche ni niveau, ni confiance, ni source."""
    seed(session, MOT_DE_PASSE)
    entetes, _employee_id = collaboratrice_validee()

    client.patch("/api/v1/profil", json={"tools": ["Docker"]}, headers=entetes)
    autoriser_la_collecte(entetes)
    jeton_poste = enregistrer_le_poste(entetes)
    synchroniser(jeton_poste, [evenement_collecteur("Docker Desktop", "e" * 64)])

    docker = competence(entetes, "docker")
    assert docker["source"] == "DECLARED"
    assert docker["level"] == 30
    assert docker["confidence"] == 0.5

    # L'écart vérifié n'est pas doublé par l'exposition.
    ecarts = client.get("/api/v1/profil/ecarts", headers=entetes).json()
    docker_ecarts = [item for item in ecarts if item["skill_code"] == "docker"]
    assert len(docker_ecarts) == 1
    assert docker_ecarts[0]["basis"] == "VERIFIED"


def test_un_evenement_d_un_autre_poste_est_rejete(session) -> None:
    """Le poste déclaré dans le relevé doit être celui du jeton."""
    seed(session, MOT_DE_PASSE)
    entetes, _employee_id = collaboratrice_validee()

    autoriser_la_collecte(entetes)
    jeton_poste = enregistrer_le_poste(entetes)

    evenement = evenement_collecteur("Angular", "f" * 64)
    evenement["device_id"] = "autre-poste"
    rapport = synchroniser(jeton_poste, [evenement])

    assert rapport["accepted"] == 0
    assert rapport["rejected"] == 1
    assert rapport["reasons"]


def test_le_referentiel_des_competences_vient_des_packs() -> None:
    """Les cibles et les formats recommandés sont ceux du référentiel canonique."""
    from app.services import analysis

    assert analysis.cible_de("docker") == 80
    assert analysis.cible_de("angular") == 70
    assert analysis.formats_recommandes("docker") == [
        "PRACTICAL",
        "PROJECT",
        "SIMULATION",
        "MULTIMEDIA",
    ]
    assert analysis.formats_recommandes("inconnu") == analysis.FORMATS_PAR_DEFAUT


def test_un_ecart_inconnu_ou_concurrent_est_refuse(session) -> None:
    """Le serveur refuse un écart inexistant et un second parcours concurrent."""
    seed(session, MOT_DE_PASSE)
    entetes, _employee_id = collaboratrice_validee()

    client.patch("/api/v1/profil", json={"tools": ["Docker"]}, headers=entetes)
    ecart_docker = ecart(entetes, "docker")

    inexistant = client.post(
        "/api/v1/formations/demandes",
        json={
            "gap_id": "00000000-0000-0000-0000-000000000000",
            "format": "PRACTICAL",
            "justification": "Écart inexistant.",
        },
        headers=entetes,
    )
    assert inexistant.status_code == 404, inexistant.text

    premiere = client.post(
        "/api/v1/formations/demandes",
        json={
            "gap_id": ecart_docker["id"],
            "format": "PRACTICAL",
            "justification": "Premier parcours.",
        },
        headers=entetes,
    )
    assert premiere.status_code == 201, premiere.text

    seconde = client.post(
        "/api/v1/formations/demandes",
        json={
            "gap_id": ecart_docker["id"],
            "format": "PROJECT",
            "justification": "Second parcours concurrent.",
        },
        headers=entetes,
    )
    assert seconde.status_code == 409, seconde.text


def test_la_decision_de_l_encadrant_est_inscrite_en_base(session) -> None:
    """La décision de l'encadrant et l'écart repris sont bien écrits en base."""
    seed(session, MOT_DE_PASSE)
    entetes, employee_id = collaboratrice_validee()

    client.patch("/api/v1/profil", json={"tools": ["Docker"]}, headers=entetes)
    ecart_docker = ecart(entetes, "docker")
    demande = client.post(
        "/api/v1/formations/demandes",
        json={
            "gap_id": ecart_docker["id"],
            "format": "PRACTICAL",
            "justification": "Parcours audité.",
        },
        headers=entetes,
    )
    assert demande.status_code == 201, demande.text
    request = demande.json()

    decision = client.post(
        f"/api/v1/formations/demandes/{request['id']}/decision",
        json={"decision": "APPROVE", "note": "Curriculum validé."},
        headers=entetes_manager(),
    )
    assert decision.status_code == 200, decision.text

    demande_en_base = session.scalar(
        select(TrainingRequest).where(TrainingRequest.id == UUID(request["id"]))
    )
    assert demande_en_base is not None
    assert demande_en_base.status.value == "APPROVED"

    ecarts_en_base = session.scalars(
        select(SkillGap).where(SkillGap.employee_id == employee_id)
    ).all()
    assert ecarts_en_base
    assert all(ecart.basis == GapBasis.VERIFIED for ecart in ecarts_en_base)


def test_la_source_de_la_declaration_est_exposee(session) -> None:
    """L'écart vérifié porte sa source : l'interface ne l'invente pas."""
    seed(session, MOT_DE_PASSE)
    entetes, _employee_id = collaboratrice_validee()

    client.patch("/api/v1/profil", json={"tools": ["Docker"]}, headers=entetes)
    ecart_docker = ecart(entetes, "docker")
    assert "CV" in ecart_docker["sources"]
    assert SkillSource.DECLARED.value == "DECLARED"
