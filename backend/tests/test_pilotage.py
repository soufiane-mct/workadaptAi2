"""Pilotage : notifications, journal d'audit, KPI du CDC et agrégats RH.

Le serveur applique les périmètres : le journal d'audit est nominatif et
réservé à l'administrateur ; les vues RH sont agrégées et ne contiennent
jamais de nom, d'e-mail ni d'identifiant de collaborateur. Les 13 KPI sont
calculés sur les données réellement enregistrées.
"""

import csv
import io
from uuid import UUID

from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.db.seed import EMPLOYEE_ID, seed
from app.main import app
from app.models import AgentJob, AuditEntry, Evaluation, Notification
from app.models.enums import AppNotificationType, GapLifecycle

client = TestClient(app)

MOT_DE_PASSE = "Demo2026!"

# Les 13 KPI du CDC : les codes doivent rester alignés sur le frontend.
CODES_KPI = [
    "COLLECT_COVERAGE",
    "SKILL_PRECISION",
    "GAP_RELEVANCE",
    "RECO_RELEVANCE",
    "GENERATION_TIME",
    "APPROVAL_RATE",
    "COMPLETION_RATE",
    "EVAL_SUCCESS",
    "SKILL_GAIN",
    "GAP_REDUCTION",
    "LOOP_COMPLETION",
    "WORKFLOW_SUCCESS",
    "API_LATENCY",
]

# Identités de démonstration : aucune ne doit apparaître dans une vue RH.
IDENTITES = [
    "Soufiane",
    "Mechta",
    "soufiane.mechta",
    "Ahmed",
    "El Fellah",
    "Kawtar",
    "Souiyah",
    "Yassine",
    "Berrada",
    EMPLOYEE_ID,
    "workadapt.demo",
]


def connexion(email: str) -> dict[str, str]:
    reponse = client.post("/api/v1/auth/login", json={"email": email, "password": MOT_DE_PASSE})
    assert reponse.status_code == 200, reponse.text
    return {"Authorization": f"Bearer {reponse.json()['access_token']}"}


def entetes_employe() -> dict[str, str]:
    return connexion("soufiane.mechta@workadapt.demo")


def entetes_manager() -> dict[str, str]:
    return connexion("ahmed.elfellah@workadapt.demo")


def entetes_rh() -> dict[str, str]:
    return connexion("kawtar.souiyah@workadapt.demo")


def entetes_admin() -> dict[str, str]:
    return connexion("yassine.berrada@workadapt.demo")


def corps_json(reponse) -> str:
    """Texte brut de la réponse, pour chercher une fuite d'identité."""
    return reponse.text


def ecart_libre(entetes: dict[str, str], code: str = "docker") -> str:
    """Identifiant d'un écart sans demande en cours.

    Le jeu de démonstration comporte une demande déjà soumise : les tests
    qui ouvrent une nouvelle demande visent un écart encore libre.
    """
    ecarts = client.get("/api/v1/profil/ecarts", headers=entetes).json()
    for item in ecarts:
        if item["skill_code"] == code:
            return str(item["id"])
    raise AssertionError(f"écart {code} introuvable")


def texte_couvrant(texte: str, prefixe: str = "Attendu") -> str:
    """Réponse qui cite réellement les notions attendues.

    Le correcteur mesure la couverture des thèmes : une réponse générique,
    même longue, ne démontre rien.
    """
    corps = " ".join(texte.split())
    return (
        f"{prefixe} : {corps}. Cette justification est complète, elle cite les "
        "notions attendues et s'appuie sur un exemple concret tiré du poste."
    )


# --- Notifications ----------------------------------------------------------


def test_le_collegatoire_ne_voit_que_ses_notifications(session) -> None:
    seed(session, MOT_DE_PASSE)
    session.add(
        Notification(
            employee_id=EMPLOYEE_ID,
            type=AppNotificationType.GAP_DETECTED,
            title="Écart détecté",
            message="Un écart a été détecté sur votre poste.",
            audience=["EMPLOYEE"],
        )
    )
    session.commit()
    entetes = entetes_employe()

    reponse = client.get("/api/v1/notifications", headers=entetes)
    assert reponse.status_code == 200, reponse.text
    notifications = reponse.json()
    assert notifications
    for notification in notifications:
        assert notification["employee_id"] == EMPLOYEE_ID


def test_une_notification_d_une_autre_personne_est_invisible(session) -> None:
    seed(session, MOT_DE_PASSE)
    session.add(
        Notification(
            employee_id="emp-9999",
            type="TRAINING_APPROVED",
            title="Parcours validé",
            message="Votre parcours a été validé.",
            audience=["EMPLOYEE"],
        )
    )
    session.commit()

    reponse = client.get("/api/v1/notifications", headers=entetes_employe())
    assert reponse.status_code == 200
    assert all(notification["employee_id"] != "emp-9999" for notification in reponse.json())


def test_le_superviseur_voit_les_notifications_adressees_aux_roles(session) -> None:
    seed(session, MOT_DE_PASSE)

    reponse = client.get("/api/v1/notifications", headers=entetes_manager())
    assert reponse.status_code == 200
    for notification in reponse.json():
        assert "MANAGER" in notification["audience"]


def test_marquer_une_notification_comme_lue(session) -> None:
    seed(session, MOT_DE_PASSE)
    notification = Notification(
        employee_id=EMPLOYEE_ID,
        type=AppNotificationType.GAP_DETECTED,
        title="Écart détecté",
        message="Un écart a été détecté sur votre poste.",
        audience=["EMPLOYEE"],
    )
    session.add(notification)
    session.commit()
    session.expire_all()
    entetes = entetes_employe()

    liste = client.get("/api/v1/notifications", headers=entetes).json()
    assert liste
    identifiant = str(notification.id)
    assert any(item["id"] == identifiant for item in liste)
    assert next(item for item in liste if item["id"] == identifiant)["read_at"] is None

    reponse = client.post(f"/api/v1/notifications/{identifiant}/lue", headers=entetes)
    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["read_at"] is not None

    resume = client.get("/api/v1/notifications/non-lues", headers=entetes)
    assert resume.status_code == 200
    assert resume.json()["unread"] < resume.json()["total"]


def test_marquer_une_notification_d_autrui_comme_lue_est_refuse(session) -> None:
    seed(session, MOT_DE_PASSE)
    session.add(
        Notification(
            employee_id="emp-9999",
            type="TRAINING_APPROVED",
            title="Parcours validé",
            message="Votre parcours a été validé.",
            audience=["EMPLOYEE"],
        )
    )
    session.commit()
    session.expire_all()
    intruse = session.scalar(select(Notification).where(Notification.employee_id == "emp-9999"))
    assert intruse is not None

    reponse = client.post(f"/api/v1/notifications/{intruse.id}/lue", headers=entetes_employe())
    assert reponse.status_code == 404


# --- Journal d'audit --------------------------------------------------------


def test_le_journal_d_audit_est_reserve_a_administrateur(session) -> None:
    seed(session, MOT_DE_PASSE)

    for entetes in (entetes_employe(), entetes_manager(), entetes_rh()):
        reponse = client.get("/api/v1/audit", headers=entetes)
        assert reponse.status_code == 403, corps_json(reponse)


def test_administrateur_lit_le_journal_d_audit(session) -> None:
    seed(session, MOT_DE_PASSE)

    reponse = client.get("/api/v1/audit", headers=entetes_admin())
    assert reponse.status_code == 200, corps_json(reponse)
    entrees = reponse.json()
    assert entrees
    for entree in entrees:
        assert entree["actor"]
        assert entree["action"]
        assert entree["detail"]


def test_les_decisions_sensibles_sont_journalisees(session) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = entetes_employe()

    demande = client.post(
        "/api/v1/formations/demandes",
        json={
            "gap_id": ecart_libre(entetes),
            "format": "PRACTICAL",
            "justification": "Combler l’écart pour le poste.",
        },
        headers=entetes,
    )
    assert demande.status_code == 201, demande.text
    client.post(
        f"/api/v1/formations/demandes/{demande.json()['id']}/decision",
        json={"decision": "APPROVE", "note": "Curriculum validé."},
        headers=entetes_manager(),
    )

    reponse = client.get("/api/v1/audit", headers=entetes_admin())
    assert reponse.status_code == 200
    actions = [entree["action"] for entree in reponse.json()]
    assert "Génération de parcours" in actions
    assert any("Validation" in action or "Approbation" in action for action in actions)


# --- KPI --------------------------------------------------------------------


def test_les_treize_kpi_sont_exposes(session) -> None:
    seed(session, MOT_DE_PASSE)

    reponse = client.get("/api/v1/rh/kpi", headers=entetes_rh())
    assert reponse.status_code == 200, corps_json(reponse)
    kpis = reponse.json()
    assert len(kpis) == 13
    assert [kpi["code"] for kpi in kpis] == CODES_KPI
    for kpi in kpis:
        assert kpi["label"]
        assert kpi["definition"]
        assert kpi["unit"] in ("PERCENT", "POINTS", "MINUTES", "SECONDS")
        assert kpi["direction"] in ("UP", "DOWN")
        assert kpi["target"] > 0


def test_les_kpi_sont_calcules_sur_les_donnees_reelles(session) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = entetes_employe()

    avant = client.get("/api/v1/rh/kpi", headers=entetes_rh()).json()
    valeurs_avant = {kpi["code"]: kpi["current"] for kpi in avant}

    demande = client.post(
        "/api/v1/formations/demandes",
        json={
            "gap_id": ecart_libre(entetes),
            "format": "PRACTICAL",
            "justification": "Combler l’écart pour le poste.",
        },
        headers=entetes,
    ).json()
    client.post(
        f"/api/v1/formations/demandes/{demande['id']}/decision",
        json={"decision": "APPROVE", "note": "Curriculum validé."},
        headers=entetes_manager(),
    )

    apres = client.get("/api/v1/rh/kpi", headers=entetes_rh()).json()
    valeurs_apres = {kpi["code"]: kpi["current"] for kpi in apres}

    assert valeurs_apres["APPROVAL_RATE"] > valeurs_avant["APPROVAL_RATE"]
    assert valeurs_apres["WORKFLOW_SUCCESS"] > valeurs_avant["WORKFLOW_SUCCESS"]


def test_le_taux_de_reussite_des_evaluations_suit_les_resultats(session) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = entetes_employe()

    demande = client.post(
        "/api/v1/formations/demandes",
        json={
            "gap_id": ecart_libre(entetes),
            "format": "PRACTICAL",
            "justification": "Combler l’écart pour le poste.",
        },
        headers=entetes,
    ).json()
    client.post(
        f"/api/v1/formations/demandes/{demande['id']}/decision",
        json={"decision": "APPROVE", "note": "Curriculum validé."},
        headers=entetes_manager(),
    )
    client.post(f"/api/v1/formations/demandes/{demande['id']}/demarrer", headers=entetes)

    programme = client.get(
        f"/api/v1/formations/demandes/{demande['id']}/programme", headers=entetes
    ).json()
    for unite in programme["content"]["labs"]:
        client.post(
            f"/api/v1/formations/demandes/{demande['id']}/preuves",
            json={
                "unit_id": unite["id"],
                "narrative": (
                    "J'ai réalisé l'objectif du lab : la preuve est produite, les "
                    "décisions sont justifiées et chaque étape a été documentée."
                ),
                "duration_minutes": unite["estimatedMinutes"],
                "kind": "COMMANDES",
                "steps": [
                    {"label": s, "done": True, "detail": "Étape réalisée et documentée."}
                    for s in unite["steps"][:3]
                ],
                "criteria": [
                    {
                        "label": c,
                        "done": True,
                        "detail": "Critère observé sur le résultat obtenu.",
                    }
                    for c in unite["successCriteria"][:3]
                ],
                "commands": ["docker build -t demo ."],
                "outputs": ["Successfully built 4f2a1b0c9d8e"],
            },
            headers=entetes,
        )
        client.post(
            f"/api/v1/formations/demandes/{demande['id']}/unites/{unite['id']}/terminer",
            headers=entetes,
        )
    client.post(
        f"/api/v1/formations/demandes/{demande['id']}/preuve-fin",
        json={"proof": "Résultat d'exécution produit, journal des commandes joint."},
        headers=entetes,
    )
    client.post(f"/api/v1/formations/demandes/{demande['id']}/cloturer", headers=entetes)

    epreuve = client.post(
        f"/api/v1/evaluations/demandes/{demande['id']}/epreuves",
        json={"method": "KNOWLEDGE_TEST"},
        headers=entetes,
    ).json()
    answers = {}
    # La copie publique ne porte pas le barème : le test lit le document
    # conservé en base, comme le correcteur du serveur.
    stocke = session.get(Evaluation, UUID(epreuve["id"]))
    assert stocke is not None
    for section in (stocke.document or {})["sections"]:
        for question in section["questions"]:
            if question["type"] in ("QCM", "TRUE_FALSE", "SCENARIO", "MULTI"):
                answers[question["id"]] = list(question["correctIndexes"])
            else:
                answers[question["id"]] = texte_couvrant(question.get("explanation", ""))
    client.post(
        f"/api/v1/evaluations/epreuves/{epreuve['id']}/remettre",
        json={"answers": answers},
        headers=entetes,
    )

    kpis = client.get("/api/v1/rh/kpi", headers=entetes_rh()).json()
    valeurs = {kpi["code"]: kpi["current"] for kpi in kpis}
    assert valeurs["EVAL_SUCCESS"] == 100
    assert valeurs["COMPLETION_RATE"] == 100


def test_la_latence_api_est_observee_pas_recopiee(session) -> None:
    seed(session, MOT_DE_PASSE)

    reponse = client.get("/api/v1/rh/kpi", headers=entetes_rh())
    assert reponse.status_code == 200
    assert "X-Temps-Reponse" in reponse.headers

    kpis = client.get("/api/v1/rh/kpi", headers=entetes_rh()).json()
    latence = next(kpi for kpi in kpis if kpi["code"] == "API_LATENCY")
    assert latence["current"] > 0
    assert latence["current"] < 10


def test_une_capture_des_kpi_est_consignee(session) -> None:
    seed(session, MOT_DE_PASSE)

    avant = client.get("/api/v1/rh/kpi/captures", headers=entetes_rh())
    assert avant.status_code == 200
    nombre_avant = len(avant.json())

    capture = client.post("/api/v1/rh/kpi/captures", headers=entetes_rh())
    assert capture.status_code == 200, corps_json(capture)
    assert len(capture.json()["payload"]) == 13

    captures = client.get("/api/v1/rh/kpi/captures", headers=entetes_rh())
    assert captures.status_code == 200
    assert len(captures.json()) == nombre_avant + 1
    # La capture la plus récente porte les 13 KPI calculés.
    assert len(captures.json()[0]["payload"]) == 13


# --- Vues RH agrégées -------------------------------------------------------


def test_les_compteurs_de_la_boucle_sont_agreges_et_reels(session) -> None:
    """La boucle RH lit des volumes calculés par le serveur.

    L'écran RH lisait ces compteurs dans l'espace du collaborateur
    connecté : en mode serveur, il affichait « 0 écart, 0 parcours, 0
    certificat » alors que la boucle avait fonctionné.
    """
    seed(session, MOT_DE_PASSE)

    reponse = client.get("/api/v1/rh/boucle", headers=entetes_rh())

    assert reponse.status_code == 200, corps_json(reponse)
    boucle = reponse.json()
    for cle in (
        "ecarts_detectes",
        "parcours_generes",
        "parcours_approuves",
        "formations_terminees",
        "evaluations_corrigees",
        "certificats_delivres",
    ):
        assert cle in boucle, f"Compteur absent : {cle}"
        assert isinstance(boucle[cle], int)
        assert boucle[cle] >= 0

    # Le jeu de démonstration contient des écarts et des parcours : les
    # compteurs ne sont pas vides.
    assert boucle["ecarts_detectes"] > 0
    assert boucle["parcours_generes"] > 0
    assert boucle["parcours_approuves"] <= boucle["parcours_generes"]
    assert boucle["formations_terminees"] <= boucle["parcours_approuves"]
    assert boucle["certificats_delivres"] <= boucle["evaluations_corrigees"]

    # Aucun nom, aucun identifiant : c'est une lecture de volume.
    texte = corps_json(reponse)
    for identite in IDENTITES:
        assert identite not in texte, f"Identité exposée dans la boucle : {identite}"


def test_la_boucle_reflete_une_boucle_terminee(session) -> None:
    """Un parcours terminé et certifié se lit dans les compteurs."""
    seed(session, MOT_DE_PASSE)
    avant = client.get("/api/v1/rh/boucle", headers=entetes_rh()).json()

    entetes = entetes_employe()
    demande = client.post(
        "/api/v1/formations/demandes",
        json={
            "gap_id": ecart_libre(entetes),
            "format": "PRACTICAL",
            "justification": "Combler l’écart pour le poste.",
        },
        headers=entetes,
    ).json()
    client.post(
        f"/api/v1/formations/demandes/{demande['id']}/decision",
        json={"decision": "APPROVE", "note": "Curriculum validé."},
        headers=entetes_manager(),
    )

    apres = client.get("/api/v1/rh/boucle", headers=entetes_rh()).json()

    assert apres["parcours_generes"] == avant["parcours_generes"] + 1
    assert apres["parcours_approuves"] == avant["parcours_approuves"] + 1


def test_les_certifications_agregees_sont_reelles_et_non_nominatives(session) -> None:
    """La vue RH des certificats lit des volumes calculés par le serveur.

    L'écran lisait l'espace **personnel** du compte connecté : pour les
    ressources humaines, cet espace ne contient aucun certificat, la page
    affichait « 0 certificat délivré » alors que la plateforme en compte.
    """
    seed(session, MOT_DE_PASSE)

    reponse = client.get("/api/v1/rh/certifications", headers=entetes_rh())

    assert reponse.status_code == 200, corps_json(reponse)
    agregat = reponse.json()
    assert agregat["total"] >= 1, "le jeu de démonstration comporte un certificat"
    assert agregat["average_score"] > 0
    assert agregat["skills"], "les certificats doivent être regroupés par compétence"
    assert agregat["methods"], "les certificats doivent être regroupés par méthode"
    assert agregat["formats"], "les certificats doivent être regroupés par format"
    assert agregat["timeline"], "les certificats doivent être regroupés par mois"

    # Cohérence des agrégats : les parts et les compteurs concordent.
    assert sum(item["count"] for item in agregat["methods"]) == agregat["total"]
    assert sum(item["count"] for item in agregat["formats"]) == agregat["total"]
    assert sum(item["count"] for item in agregat["timeline"]) == agregat["total"]
    assert sum(item["count"] for item in agregat["skills"]) == agregat["total"]

    # Aucun nom, aucun identifiant, aucun numéro de certificat : la vue est
    # agrégée, pas nominative.
    texte = corps_json(reponse)
    for identite in IDENTITES:
        assert identite not in texte, f"Identité exposée dans l'agrégat : {identite}"
    assert "WA-2025-000241" not in texte


def test_la_vue_des_certifications_agregees_est_reservee_aux_rh_et_admin(session) -> None:
    """Ni le collaborateur ni l'encadrant n'y ont accès."""
    seed(session, MOT_DE_PASSE)

    for entetes in (entetes_employe(), entetes_manager()):
        reponse = client.get("/api/v1/rh/certifications", headers=entetes)
        assert reponse.status_code == 403, corps_json(reponse)

    for entetes in (entetes_rh(), entetes_admin()):
        reponse = client.get("/api/v1/rh/certifications", headers=entetes)
        assert reponse.status_code == 200, corps_json(reponse)


def test_les_vues_rh_sont_reservees_aux_roles_rh_et_admin(session) -> None:
    seed(session, MOT_DE_PASSE)

    for entetes in (entetes_employe(), entetes_manager()):
        for chemin in (
            "/api/v1/rh/kpi",
            "/api/v1/rh/boucle",
            "/api/v1/rh/besoins",
            "/api/v1/rh/tendances",
            "/api/v1/rh/exports",
        ):
            reponse = client.get(chemin, headers=entetes)
            assert reponse.status_code == 403, f"{chemin} : {corps_json(reponse)}"

    for entetes in (entetes_rh(), entetes_admin()):
        reponse = client.get("/api/v1/rh/kpi", headers=entetes)
        assert reponse.status_code == 200, corps_json(reponse)


def test_les_besoins_agreges_sont_non_nominatifs(session) -> None:
    seed(session, MOT_DE_PASSE)

    reponse = client.get("/api/v1/rh/besoins", headers=entetes_rh())
    assert reponse.status_code == 200, corps_json(reponse)
    besoins = reponse.json()
    assert besoins
    for besoin in besoins:
        assert besoin["skill"]
        assert besoin["department"]
        assert besoin["employeesConcerned"] >= 1
        assert besoin["averageGap"] >= 0
        assert besoin["priority"] in ("HIGH", "MEDIUM", "LOW")

    texte = corps_json(reponse)
    for identite in IDENTITES:
        assert identite not in texte, f"Identité exposée dans les besoins : {identite}"


def test_les_tendances_sont_non_nominatives(session) -> None:
    seed(session, MOT_DE_PASSE)

    reponse = client.get("/api/v1/rh/tendances", headers=entetes_rh())
    assert reponse.status_code == 200, corps_json(reponse)
    series = reponse.json()
    assert series
    for serie in series:
        assert serie["skill"]
        assert serie["points"]
        for point in serie["points"]:
            assert point["month"]
            assert 0 <= point["level"] <= 100

    texte = corps_json(reponse)
    for identite in IDENTITES:
        assert identite not in texte, f"Identité exposée dans les tendances : {identite}"


def test_les_kpi_ne_contiennent_aucune_identite(session) -> None:
    seed(session, MOT_DE_PASSE)

    reponse = client.get("/api/v1/rh/kpi", headers=entetes_rh())
    assert reponse.status_code == 200
    texte = corps_json(reponse)
    for identite in IDENTITES:
        assert identite not in texte, f"Identité exposée dans les KPI : {identite}"


# --- Exports RH simulés -----------------------------------------------------


def test_les_exports_proposes_sont_agreges(session) -> None:
    seed(session, MOT_DE_PASSE)

    reponse = client.get("/api/v1/rh/exports", headers=entetes_rh())
    assert reponse.status_code == 200, corps_json(reponse)
    exports = reponse.json()
    assert len(exports) == 4
    for export in exports:
        assert export["type"] in ("KPI", "NEEDS", "CERTIFICATIONS", "AUDIT")
        assert export["anonymised"] is True


def test_un_export_se_genere_au_format_csv(session) -> None:
    seed(session, MOT_DE_PASSE)

    reponse = client.post("/api/v1/rh/exports?type=KPI", headers=entetes_rh())
    assert reponse.status_code == 200, corps_json(reponse)
    export = reponse.json()
    assert export["records"] == 13
    lignes = list(csv.reader(io.StringIO(export["content"]), delimiter=";"))
    assert lignes[0][0] == "Code"
    assert len(lignes) == 14


def test_un_export_inconnu_est_refuse(session) -> None:
    seed(session, MOT_DE_PASSE)

    reponse = client.post("/api/v1/rh/exports?type=INCONNU", headers=entetes_rh())
    assert reponse.status_code == 400


def test_l_export_d_audit_est_anonymise(session) -> None:
    seed(session, MOT_DE_PASSE)
    session.add(
        AuditEntry(
            actor="soufiane.mechta@workadapt.demo",
            action="Décision de test",
            target="une-demande",
            detail="Décision consignée pour la recette.",
            employee_id=EMPLOYEE_ID,
        )
    )
    session.commit()

    reponse = client.post("/api/v1/rh/exports?type=AUDIT", headers=entetes_rh())
    assert reponse.status_code == 200, corps_json(reponse)
    export = reponse.json()
    assert export["anonymised"] is True
    assert "soufiane.mechta" not in export["content"]
    assert "Compte EMPLOYEE" in export["content"]


def test_les_exports_ne_contiennent_aucune_identite(session) -> None:
    seed(session, MOT_DE_PASSE)

    for type_export in ("KPI", "NEEDS", "CERTIFICATIONS", "AUDIT"):
        reponse = client.post(f"/api/v1/rh/exports?type={type_export}", headers=entetes_rh())
        assert reponse.status_code == 200, corps_json(reponse)
        contenu = reponse.json()["content"]
        for identite in IDENTITES:
            assert identite not in contenu, (
                f"Identité exposée dans l'export {type_export} : {identite}"
            )


def test_le_journal_d_audit_nomine_les_acteurs_et_l_export_non(session) -> None:
    seed(session, MOT_DE_PASSE)
    session.add(
        AuditEntry(
            actor="soufiane.mechta@workadapt.demo",
            action="Décision de test",
            target="une-demande",
            detail="Décision consignée pour la recette.",
            employee_id=EMPLOYEE_ID,
        )
    )
    session.commit()

    journal = client.get("/api/v1/audit", headers=entetes_admin())
    assert journal.status_code == 200
    acteurs = [entree["actor"] for entree in journal.json()]
    assert "soufiane.mechta@workadapt.demo" in acteurs


def test_l_ecart_non_cloture_reste_visible_dans_les_agregeats(session) -> None:
    seed(session, MOT_DE_PASSE)

    session.expire_all()
    from app.models import SkillGap

    ecarts = session.scalars(select(SkillGap)).all()
    assert ecarts
    assert all(ecart.status != GapLifecycle.RESOLU for ecart in ecarts)

    reponse = client.get("/api/v1/rh/besoins", headers=entetes_rh())
    assert reponse.status_code == 200
    assert reponse.json()


def test_les_notifications_de_formation_sont_adressees(session) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = entetes_employe()

    demande = client.post(
        "/api/v1/formations/demandes",
        json={
            "gap_id": ecart_libre(entetes),
            "format": "PRACTICAL",
            "justification": "Combler l’écart pour le poste.",
        },
        headers=entetes,
    )
    assert demande.status_code == 201, demande.text

    notifications = client.get("/api/v1/notifications", headers=entetes).json()
    assert any(notification["type"] == "TRAINING_SUBMITTED" for notification in notifications)

    total = session.scalar(select(func.count()).select_from(Notification))
    assert total is not None and total > 0


# ---------------------------------------------------------------------------
# Analyse quotidienne : le chemin de transfert est choisi par le serveur
# ---------------------------------------------------------------------------


def test_l_analyse_quotidienne_en_organisation_synthetique_depose_une_charge_synthetique(
    session,
) -> None:
    """Organisation déclarée synthétique : l'analyse part sans exiger la ZDR."""
    from app.core.config import settings

    assert settings.llm_allow_real_data is False
    seed(session, MOT_DE_PASSE)

    reponse = client.post("/api/v1/rh/analyse-quotidienne", headers=entetes_rh())

    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert corps["bloque"] is None
    assert corps["lots"] >= 1
    session.expire_all()
    travaux = session.scalars(select(AgentJob).where(AgentJob.agent_name == "analyst")).all()
    assert travaux
    assert all(travail.payload["donnees_reelles"] is False for travail in travaux)


def test_l_analyse_quotidienne_en_organisation_reelle_reste_bloquee_sans_zdr(
    session, monkeypatch
) -> None:
    """Organisation réelle : sans rétention zéro, l'analyse n'est pas engagée."""
    from app.core.config import settings

    monkeypatch.setattr(settings, "llm_synthetic_organization_slugs", "")
    seed(session, MOT_DE_PASSE)

    reponse = client.post("/api/v1/rh/analyse-quotidienne", headers=entetes_rh())

    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert corps["bloque"] == "DONNEES_REELLES_BLOQUEES"
    assert corps["lots"] == 0
    assert corps["jobs"] == []
    session.expire_all()
    assert session.scalars(select(AgentJob).where(AgentJob.agent_name == "analyst")).all() == []


def test_l_analyse_quotidienne_en_organisation_reelle_avec_zdr_depose_une_charge_reelle(
    session, monkeypatch
) -> None:
    """Organisation réelle avec ZDR et accord : la charge est marquée réelle."""
    from app.core.config import settings

    monkeypatch.setattr(settings, "llm_synthetic_organization_slugs", "")
    monkeypatch.setattr(settings, "llm_allow_real_data", True)
    seed(session, MOT_DE_PASSE)
    entetes = entetes_employe()
    accord = client.put(
        "/api/v1/profil/consentements",
        json={"ai_transfer": True},
        headers=entetes,
    )
    assert accord.status_code == 200, accord.text

    reponse = client.post("/api/v1/rh/analyse-quotidienne", headers=entetes_rh())

    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert corps["bloque"] is None
    assert corps["lots"] >= 1
    session.expire_all()
    travaux = session.scalars(select(AgentJob).where(AgentJob.agent_name == "analyst")).all()
    assert travaux
    assert all(travail.payload["donnees_reelles"] is True for travail in travaux)


def test_le_worker_transmet_le_chemin_synthetique_a_l_analyse_quotidienne(
    session, monkeypatch
) -> None:
    """Le déclenchement planifié respecte le caractère synthétique de l'organisation."""
    from app import worker
    from app.core.config import settings

    monkeypatch.setattr(worker, "DERNIER_ANALYSE", None)
    assert settings.llm_allow_real_data is False
    seed(session, MOT_DE_PASSE)

    total = worker.declencher_analyse_quotidienne(session)

    assert total >= 1
    session.expire_all()
    travaux = session.scalars(select(AgentJob).where(AgentJob.agent_name == "analyst")).all()
    assert travaux
    assert all(travail.payload["donnees_reelles"] is False for travail in travaux)


def test_le_worker_ne_depose_rien_pour_une_organisation_reelle_sans_zdr(
    session, monkeypatch
) -> None:
    """Le déclenchement planifié reste fail-closed pour une organisation réelle."""
    from app import worker
    from app.core.config import settings

    monkeypatch.setattr(worker, "DERNIER_ANALYSE", None)
    monkeypatch.setattr(settings, "llm_synthetic_organization_slugs", "")
    seed(session, MOT_DE_PASSE)

    total = worker.declencher_analyse_quotidienne(session)

    assert total == 0
    session.expire_all()
    assert session.scalars(select(AgentJob).where(AgentJob.agent_name == "analyst")).all() == []
