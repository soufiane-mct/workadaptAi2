"""Profil, consentements et compétences du collaborateur connecté."""

from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.db.seed import EMPLOYEE_ID, seed
from app.main import app
from app.models import (
    AgentJob,
    AuditEntry,
    CollectionEvent,
    Consent,
    ConsentEvent,
    EmployeeProfile,
    Skill,
    SkillEstimate,
    SkillGap,
)
from app.models.enums import AgentJobStatus, CollectionSource

client = TestClient(app)

MOT_DE_PASSE = "Demo2026!"
MOT_DE_PASSE_INSCRIPTION = "MotDePasse2026!"


def connexion(email: str = "soufiane.mechta@workadapt.demo") -> dict[str, str]:
    reponse = client.post("/api/v1/auth/login", json={"email": email, "password": MOT_DE_PASSE})
    assert reponse.status_code == 200, reponse.text
    return {"Authorization": f"Bearer {reponse.json()['access_token']}"}


def test_profil_du_collaborateur_connecte(session) -> None:
    seed(session, MOT_DE_PASSE)

    reponse = client.get("/api/v1/profil", headers=connexion())

    assert reponse.status_code == 200
    corps = reponse.json()
    assert corps["employee_id"] == EMPLOYEE_ID
    assert corps["first_name"] == "Soufiane"
    assert corps["last_name"] == "Mechta"
    assert corps["department"] == "Ingénierie"
    assert corps["onboarding_completed_at"] is not None


def test_modification_du_profil_par_le_collaborateur(session) -> None:
    seed(session, MOT_DE_PASSE)

    reponse = client.patch(
        "/api/v1/profil",
        json={"job_title": "Développeur backend", "goals": "Renforcer l'industrialisation."},
        headers=connexion(),
    )

    assert reponse.status_code == 200
    assert reponse.json()["job_title"] == "Développeur backend"

    session.expire_all()
    profil = session.scalar(select(EmployeeProfile))
    assert profil is not None
    assert profil.job_title == "Développeur backend"


def test_espace_profil_reserve_aux_collaborateurs(session) -> None:
    seed(session, MOT_DE_PASSE)

    reponse = client.get("/api/v1/profil", headers=connexion("kawtar.souiyah@workadapt.demo"))

    assert reponse.status_code == 403
    assert "collaborateurs" in reponse.json()["detail"]


def test_espace_profil_exige_une_session(session) -> None:
    reponse = client.get("/api/v1/profil")

    assert reponse.status_code == 401


def test_consentements_lus_du_collaborateur(session) -> None:
    seed(session, MOT_DE_PASSE)

    reponse = client.get("/api/v1/profil/consentements", headers=connexion())

    assert reponse.status_code == 200
    corps = reponse.json()
    assert corps["employee_id"] == EMPLOYEE_ID
    assert corps["collect"] is True
    assert corps["share_with_supervisor"] is True
    # Le consentement IA est un consentement **distinct** : il ne dépend
    # ni de la collecte, ni du partage.
    assert corps["ai_transfer"] is False


def test_le_consentement_ia_est_revovable_independamment(session) -> None:
    """Le transfert vers Groq se retire sans toucher à la collecte."""
    seed(session, MOT_DE_PASSE)

    reponse = client.put(
        "/api/v1/profil/consentements",
        json={"ai_transfer": True, "reason": "Accord"},
        headers=connexion(),
    )

    assert reponse.status_code == 200
    corps = reponse.json()
    assert corps["ai_transfer"] is True
    assert corps["collect"] is True
    assert corps["share_with_supervisor"] is True

    retrait = client.put(
        "/api/v1/profil/consentements",
        json={"ai_transfer": False, "reason": "Retrait"},
        headers=connexion(),
    )
    assert retrait.status_code == 200
    assert retrait.json()["ai_transfer"] is False
    assert retrait.json()["collect"] is True


def test_le_retrait_du_consentement_ia_est_trace(session) -> None:
    """Le changement de consentement IA laisse une trace, comme les autres."""
    seed(session, MOT_DE_PASSE)

    client.put(
        "/api/v1/profil/consentements",
        json={"ai_transfer": True, "reason": "Accord"},
        headers=connexion(),
    )

    evenement = session.scalar(select(ConsentEvent).order_by(ConsentEvent.changed_at.desc()))
    assert evenement is not None
    assert evenement.ai_transfer is True
    assert evenement.reason == "Accord"


def test_retrait_du_consentement_suspend_la_collecte(session) -> None:
    seed(session, MOT_DE_PASSE)

    reponse = client.put(
        "/api/v1/profil/consentements",
        json={"collect": False, "reason": "Retrait"},
        headers=connexion(),
    )

    assert reponse.status_code == 200
    assert reponse.json()["collect"] is False

    session.expire_all()
    consentement = session.scalar(select(Consent).where(Consent.employee_id == EMPLOYEE_ID))
    assert consentement is not None
    assert consentement.collect is False


def test_partage_superviseur_est_revovable_independamment(session) -> None:
    seed(session, MOT_DE_PASSE)

    reponse = client.put(
        "/api/v1/profil/consentements",
        json={"share_with_supervisor": False},
        headers=connexion(),
    )

    assert reponse.status_code == 200
    corps = reponse.json()
    assert corps["share_with_supervisor"] is False
    assert corps["collect"] is True


def test_changement_de_consentement_produit_un_evenement_et_un_audit(session) -> None:
    seed(session, MOT_DE_PASSE)

    client.put(
        "/api/v1/profil/consentements",
        json={"collect": False, "reason": "Demande du collaborateur"},
        headers=connexion(),
    )

    evenement = session.scalar(select(ConsentEvent).order_by(ConsentEvent.changed_at.desc()))
    entree = session.scalar(
        select(AuditEntry).where(AuditEntry.action == "Modification des consentements")
    )
    assert evenement is not None
    assert evenement.employee_id == EMPLOYEE_ID
    assert evenement.reason == "Demande du collaborateur"
    assert entree is not None


def test_le_cv_transmis_est_analyse_et_conserve_par_le_serveur(session) -> None:
    seed(session, MOT_DE_PASSE)
    contenu = (
        "Curriculum vitae de Soufiane Mechta\n"
        "Développeur backend.\n"
        "Docker : construction d'images multi-étapes et docker compose pour les tests.\n"
        "Git et GitLab CI pour l'intégration continue.\n"
        "Tests automatisés avec pytest et Cypress.\n"
    ).encode()

    reponse = client.post(
        "/api/v1/profil/cv",
        files={"fichier": ("cv.txt", contenu, "text/plain")},
        headers=connexion(),
    )

    assert reponse.status_code == 200, reponse.text
    analyse = reponse.json()["cv"]
    assert analyse is not None
    assert analyse["fileName"] == "cv.txt"
    # Les compétences citées sont celles que le texte contient réellement.
    assert "Docker" in analyse["skills"]
    assert "Git" in analyse["skills"]
    assert "CI/CD" in analyse["skills"]
    lignes = {item["code"]: item["lignes"] for item in analyse["competences"]}
    assert lignes["docker"] == [3]

    # Le profil conserve l'analyse, et le fil de collecte porte le document.
    session.expire_all()
    profil = session.scalar(select(EmployeeProfile))
    assert profil is not None
    assert profil.cv is not None
    assert profil.cv["fileName"] == "cv.txt"

    evenements = session.scalars(
        select(CollectionEvent).where(CollectionEvent.source == CollectionSource.CV)
    ).all()
    assert len(evenements) == 1
    assert evenements[0].observed is False
    assert "docker" in evenements[0].skill_codes


def test_le_cv_transmis_apparait_dans_le_fil_de_collecte(session) -> None:
    seed(session, MOT_DE_PASSE)
    contenu = (
        "Curriculum vitae de Soufiane Mechta\n"
        "Docker : construction d'images multi-étapes.\n"
        "Git et GitLab CI pour l'intégration continue.\n"
    ).encode()

    client.post(
        "/api/v1/profil/cv",
        files={"fichier": ("cv.txt", contenu, "text/plain")},
        headers=connexion(),
    )

    reponse = client.get("/api/v1/collecte/evenements?jours=30", headers=connexion())

    assert reponse.status_code == 200, reponse.text
    evenements = reponse.json()
    cv = next((evenement for evenement in evenements if evenement["source"] == "CV"), None)
    # Le document déposé est visible dans le fil : sans cela, le collaborateur
    # ne verrait jamais la trace de ce qu'il a transmis.
    assert cv is not None
    assert cv["label"] == "CV transmis — cv.txt"
    # Une déclaration n'est jamais présentée comme un fait observé.
    assert cv["observed"] is False
    assert "docker" in cv["skill_codes"]


def test_un_cv_illisible_est_refuse_explicitement(session) -> None:
    seed(session, MOT_DE_PASSE)

    reponse = client.post(
        "/api/v1/profil/cv",
        files={"fichier": ("cv.docx", b"PK\x03\x04 contenu opaque", "application/vnd.ms-word")},
        headers=connexion(),
    )

    assert reponse.status_code == 422, reponse.text
    assert "non pris en charge" in reponse.json()["detail"]


# --------------------------------------------------------------------------
# Agent « lecture de document »
# --------------------------------------------------------------------------


def test_le_statut_de_l_agent_cv_est_servi_par_le_serveur(session) -> None:
    """Sans document lu, l'agent ne montre rien : il ne comble pas le vide."""
    seed(session, MOT_DE_PASSE)

    reponse = client.get("/api/v1/profil/agents/cv", headers=connexion())

    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert corps["statut"] == "NON_DEMANDE"
    assert corps["extraction"] is None
    assert corps["message"]


def test_le_blocage_du_transfert_est_explique_apres_un_cv(session) -> None:
    """Le CV est lu par l'analyse déterministe ; l'agent, lui, est bloqué.

    Tant que la rétention zéro du fournisseur n'est pas prouvée, aucune
    donnée réelle ne sort : l'interface doit le dire, pas le masquer.
    """
    seed(session, MOT_DE_PASSE)
    contenu = (
        "Curriculum vitae de Soufiane Mechta\n"
        "Docker : construction d'images multi-étapes et docker compose pour les tests.\n"
    ).encode()

    client.post(
        "/api/v1/profil/cv",
        files={"fichier": ("cv.txt", contenu, "text/plain")},
        headers=connexion(),
    )

    reponse = client.get("/api/v1/profil/agents/cv", headers=connexion())

    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert corps["code_erreur"] == "DONNEES_REELLES_BLOQUEES"
    assert "rétention zéro" in corps["message"]
    assert corps["extraction"] is None


def test_le_travail_de_lecture_est_depose_quand_le_transfert_est_autorise(
    session, monkeypatch
) -> None:
    """Quand le transfert est autorisé, le travail part dans la file."""
    from app.core.config import settings

    monkeypatch.setattr(settings, "llm_allow_real_data", True)
    seed(session, MOT_DE_PASSE)
    client.put(
        "/api/v1/profil/consentements",
        json={"ai_transfer": True},
        headers=connexion(),
    )
    contenu = (
        "Curriculum vitae de Soufiane Mechta\n"
        "Docker : construction d'images multi-étapes et docker compose pour les tests.\n"
    ).encode()

    client.post(
        "/api/v1/profil/cv",
        files={"fichier": ("cv.txt", contenu, "text/plain")},
        headers=connexion(),
    )

    session.expire_all()
    travaux = session.scalars(select(AgentJob)).all()
    assert len(travaux) == 1
    assert travaux[0].agent_name == "lecture_document"
    assert travaux[0].status == AgentJobStatus.PENDING

    reponse = client.get("/api/v1/profil/agents/cv", headers=connexion())
    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["statut"] == "EN_ATTENTE"
    assert reponse.json()["extraction"] is None


def test_le_cv_en_organisation_synthetique_depose_une_charge_synthetique(session) -> None:
    """Organisation déclarée synthétique : le travail part sans exiger la ZDR."""
    from app.core.config import settings

    assert settings.llm_allow_real_data is False
    seed(session, MOT_DE_PASSE)
    entetes = connexion()
    client.put(
        "/api/v1/profil/consentements",
        json={"ai_transfer": True},
        headers=entetes,
    )
    contenu = (
        "Curriculum vitae de Soufiane Mechta\n"
        "Docker : construction d'images multi-étapes et docker compose pour les tests.\n"
    ).encode()

    reponse = client.post(
        "/api/v1/profil/cv",
        files={"fichier": ("cv.txt", contenu, "text/plain")},
        headers=entetes,
    )

    assert reponse.status_code == 200, reponse.text
    session.expire_all()
    travaux = session.scalars(select(AgentJob)).all()
    assert len(travaux) == 1
    assert travaux[0].agent_name == "lecture_document"
    assert travaux[0].payload["donnees_reelles"] is False


def test_le_cv_en_organisation_reelle_reste_bloque_sans_zdr(session, monkeypatch) -> None:
    """Organisation réelle : sans rétention zéro, aucun travail n'est déposé."""
    from app.core.config import settings

    monkeypatch.setattr(settings, "llm_synthetic_organization_slugs", "")
    seed(session, MOT_DE_PASSE)
    entetes = connexion()
    client.put(
        "/api/v1/profil/consentements",
        json={"ai_transfer": True},
        headers=entetes,
    )
    contenu = b"Docker : construction d'images multi-etapes.\n"

    reponse = client.post(
        "/api/v1/profil/cv",
        files={"fichier": ("cv.txt", contenu, "text/plain")},
        headers=entetes,
    )

    assert reponse.status_code == 200, reponse.text
    session.expire_all()
    assert session.scalars(select(AgentJob)).all() == []
    statut = client.get("/api/v1/profil/agents/cv", headers=entetes)
    assert statut.status_code == 200, statut.text
    assert statut.json()["code_erreur"] == "DONNEES_REELLES_BLOQUEES"


def test_le_cv_en_organisation_reelle_transmet_une_charge_reelle(
    session, monkeypatch
) -> None:
    """Organisation réelle avec ZDR et accord : la charge est marquée réelle."""
    from app.core.config import settings

    monkeypatch.setattr(settings, "llm_synthetic_organization_slugs", "")
    monkeypatch.setattr(settings, "llm_allow_real_data", True)
    seed(session, MOT_DE_PASSE)
    entetes = connexion()
    client.put(
        "/api/v1/profil/consentements",
        json={"ai_transfer": True},
        headers=entetes,
    )
    contenu = b"Docker : construction d'images multi-etapes.\n"

    reponse = client.post(
        "/api/v1/profil/cv",
        files={"fichier": ("cv.txt", contenu, "text/plain")},
        headers=entetes,
    )

    assert reponse.status_code == 200, reponse.text
    session.expire_all()
    travaux = session.scalars(select(AgentJob)).all()
    assert len(travaux) == 1
    assert travaux[0].payload["donnees_reelles"] is True


def test_le_consentement_ia_non_accorde_empeche_le_depot(session, monkeypatch) -> None:
    """Sans consentement IA, aucun travail n'est déposé."""
    from app.core.config import settings

    monkeypatch.setattr(settings, "llm_allow_real_data", True)
    seed(session, MOT_DE_PASSE)
    contenu = b"Docker : construction d'images multi-etapes.\n"

    client.post(
        "/api/v1/profil/cv",
        files={"fichier": ("cv.txt", contenu, "text/plain")},
        headers=connexion(),
    )

    session.expire_all()
    assert session.scalars(select(AgentJob)).all() == []

    reponse = client.get("/api/v1/profil/agents/cv", headers=connexion())
    assert reponse.json()["code_erreur"] == "CONSENTEMENT_IA_RETIRE"


def test_le_cv_ne_peut_pas_etre_depose_par_un_encadrant(session) -> None:
    seed(session, MOT_DE_PASSE)

    reponse = client.post(
        "/api/v1/profil/cv",
        files={"fichier": ("cv.txt", b"Docker", "text/plain")},
        headers=connexion("ahmed.elfellah@workadapt.demo"),
    )

    assert reponse.status_code == 403, reponse.text


def test_competences_et_ecarts_du_collaborateur(session) -> None:
    seed(session, MOT_DE_PASSE)

    reponse = client.get("/api/v1/profil/competences", headers=connexion())

    assert reponse.status_code == 200
    corps = reponse.json()
    assert corps["employee_id"] == EMPLOYEE_ID
    assert len(corps["skills"]) == 6
    assert len(corps["gaps"]) == 6
    assert {gap["skill_code"] for gap in corps["gaps"]} >= {"docker", "cicd", "kubernetes"}


def test_ecart_calcule_par_postgres_et_non_recalcule(session) -> None:
    seed(session, MOT_DE_PASSE)

    reponse = client.get("/api/v1/profil/ecarts", headers=connexion())

    ecarts = reponse.json()
    docker = next(ecart for ecart in ecarts if ecart["skill_code"] == "docker")
    assert docker["current_level"] == 45
    assert docker["target_level"] == 80
    assert docker["gap"] == 35
    assert docker["priority"] == "HIGH"


def test_competences_ne_exposent_pas_un_autre_collaborateur(session, valider) -> None:
    seed(session, MOT_DE_PASSE)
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

    reponse = client.get("/api/v1/profil/competences", headers={"Authorization": f"Bearer {jeton}"})

    assert reponse.status_code == 200
    corps = reponse.json()
    assert corps["skills"] == []
    assert corps["gaps"] == []


def test_competences_ne_englobrent_que_le_propre_collaborateur(session) -> None:
    seed(session, MOT_DE_PASSE)

    reponse = client.get("/api/v1/profil/competences", headers=connexion())

    session.expire_all()
    total = session.scalar(select(func.count()).select_from(SkillEstimate))
    competences = session.scalar(select(func.count()).select_from(Skill))
    ecarts = session.scalar(select(func.count()).select_from(SkillGap))
    assert total == 6
    assert competences == 6
    assert ecarts == 6
    assert len(reponse.json()["skills"]) == total
    assert len(reponse.json()["gaps"]) == ecarts
