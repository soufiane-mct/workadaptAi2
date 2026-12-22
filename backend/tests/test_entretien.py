"""Entretien de diagnostic : questionnaire serveur, réponses conservées."""

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db.seed import EMPLOYEE_ID, seed
from app.main import app
from app.models import AgentJob, CollectionEvent, Skill, SkillEstimate, SkillGap
from app.models.enums import CollectionSource, SkillSource

client = TestClient(app)

MOT_DE_PASSE = "Demo2026!"

#: Réponse volontairement dense : elle cite un outil du référentiel.
REPONSE_CONCRETE = (
    "Je construis les images Docker de l'API, je les pousse sur GitLab CI, "
    "et je vérifie le déploiement avec les tests automatisés et les logs du conteneur."
)


def connexion() -> dict[str, str]:
    reponse = client.post(
        "/api/v1/auth/login",
        json={"email": "soufiane.mechta@workadapt.demo", "password": MOT_DE_PASSE},
    )
    assert reponse.status_code == 200, reponse.text
    return {"Authorization": f"Bearer {reponse.json()['access_token']}"}


def test_le_questionnaire_est_servi_par_le_serveur(session) -> None:
    seed(session, MOT_DE_PASSE)

    reponse = client.get("/api/v1/profil/entretien", headers=connexion())

    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    themes = [etape["theme"] for etape in corps["script"]]
    assert "Pratiques quotidiennes" in themes
    assert "Résolution de problème" in themes
    # Sans entretien conservé, il n'y a ni session ni diagnostic.
    assert corps["session"] is None
    assert corps["diagnostic"] is None


def test_les_reponses_sont_conservees_par_le_serveur(session) -> None:
    seed(session, MOT_DE_PASSE)

    reponse = client.post(
        "/api/v1/profil/entretien",
        json={
            "answers": {"daily": REPONSE_CONCRETE},
            "statuses": {"daily": "VALIDE", "recent": "PASSEE"},
        },
        headers=connexion(),
    )

    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert corps["diagnostic"] is not None
    assert corps["event_id"] is not None

    evenement = session.scalar(
        select(CollectionEvent).where(CollectionEvent.id == corps["event_id"])
    )
    assert evenement is not None
    assert evenement.source == CollectionSource.INTERVIEW
    # Une réponse est une déclaration : elle n'est jamais présentée comme un fait observé.
    assert evenement.observed is False
    assert evenement.payload["answers"]["daily"] == REPONSE_CONCRETE
    assert evenement.payload["statuses"]["recent"] == "PASSEE"
    # La source INTERVIEW est désormais branchée : elle n'est plus NOT_CONNECTED.
    assert (
        session.scalar(
            select(CollectionEvent)
            .where(CollectionEvent.source == CollectionSource.INTERVIEW)
            .where(CollectionEvent.employee_id == EMPLOYEE_ID)
        )
        is not None
    )


def test_le_diagnostic_du_navigateur_n_est_jamais_repris(session) -> None:
    seed(session, MOT_DE_PASSE)

    reponse = client.post(
        "/api/v1/profil/entretien",
        json={
            "answers": {"daily": REPONSE_CONCRETE},
            "statuses": {"daily": "VALIDE"},
            # Le navigateur tente d'imposer son propre score.
            "diagnostic": {"globalScore": 100, "strengths": ["score inventé"]},
        },
        headers=connexion(),
    )

    assert reponse.status_code == 200, reponse.text
    diagnostic = reponse.json()["diagnostic"]
    # Le serveur recalcule : le score transmis n'est pas repris.
    assert diagnostic["globalScore"] != 100
    assert "score inventé" not in diagnostic["strengths"]


def test_une_citation_cree_une_declaration_sourced_interview(session) -> None:
    seed(session, MOT_DE_PASSE)
    # Précondition : Kubernetes n'a ni estimation ni écart. La citation de
    # l'entretien doit alors créer les deux, avec la bonne source.
    skill = session.scalar(select(Skill).where(Skill.code == "kubernetes"))
    assert skill is not None
    for estimation in session.scalars(
        select(SkillEstimate).where(SkillEstimate.skill_id == skill.id)
    ).all():
        session.delete(estimation)
    for ecart in session.scalars(select(SkillGap).where(SkillGap.skill_id == skill.id)).all():
        session.delete(ecart)
    session.commit()

    reponse = client.post(
        "/api/v1/profil/entretien",
        json={
            "answers": {
                "daily": REPONSE_CONCRETE,
                "learning": (
                    "Je découvre Kubernetes en montant un cluster minikube, avec Helm "
                    "pour les déploiements et les tests d'intégration sur le poste."
                ),
            },
            "statuses": {"daily": "VALIDE", "learning": "VALIDE"},
        },
        headers=connexion(),
    )

    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert "docker" in corps["declared_skills"]
    assert "git" in corps["declared_skills"]
    assert "kubernetes" in corps["declared_skills"]

    estimation = session.scalar(select(SkillEstimate).where(SkillEstimate.skill_id == skill.id))
    assert estimation is not None
    assert estimation.source == SkillSource.DECLARED

    ecart = session.scalar(
        select(SkillGap)
        .where(SkillGap.skill_id == skill.id)
        .where(SkillGap.employee_id == EMPLOYEE_ID)
    )
    assert ecart is not None
    # L'écart porte la source du document qui l'a produit, pas celle du CV.
    assert list(ecart.sources) == [CollectionSource.INTERVIEW.value]


def test_une_declaration_n_ecrit_jamais_un_niveau_observe(session) -> None:
    seed(session, MOT_DE_PASSE)
    skill = session.scalar(select(Skill).where(Skill.code == "docker"))
    assert skill is not None
    avant = session.scalar(select(SkillEstimate).where(SkillEstimate.skill_id == skill.id))
    assert avant is not None
    niveau_avant = avant.level

    client.post(
        "/api/v1/profil/entretien",
        json={
            "answers": {"daily": REPONSE_CONCRETE},
            "statuses": {"daily": "VALIDE"},
        },
        headers=connexion(),
    )

    apres = session.scalar(select(SkillEstimate).where(SkillEstimate.skill_id == skill.id))
    assert apres is not None
    assert apres.source == SkillSource.OBSERVED
    assert apres.level == niveau_avant


def test_une_reponse_hors_questionnaire_est_ignoree(session) -> None:
    seed(session, MOT_DE_PASSE)

    reponse = client.post(
        "/api/v1/profil/entretien",
        json={
            "answers": {"theme_inconnu": "Une réponse qui ne correspond à aucun thème."},
            "statuses": {"theme_inconnu": "VALIDE"},
        },
        headers=connexion(),
    )

    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    evenement = session.scalar(
        select(CollectionEvent).where(CollectionEvent.id == corps["event_id"])
    )
    assert evenement is not None
    assert evenement.payload["answers"] == {}


def test_l_entretien_conserve_est_relu_apres_un_rechargement(session) -> None:
    seed(session, MOT_DE_PASSE)

    client.post(
        "/api/v1/profil/entretien",
        json={
            "answers": {"daily": REPONSE_CONCRETE},
            "statuses": {"daily": "VALIDE"},
        },
        headers=connexion(),
    )

    reponse = client.get("/api/v1/profil/entretien", headers=connexion())

    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert corps["session"] is not None
    assert corps["session"]["answers"]["daily"] == REPONSE_CONCRETE
    assert corps["diagnostic"] is not None
    assert corps["diagnostic"]["globalScore"] > 0


def test_un_encadrant_ne_peut_pas_ecrire_dans_l_entretien_d_un_collaborateur(session) -> None:
    seed(session, MOT_DE_PASSE)
    compte = client.post(
        "/api/v1/auth/login",
        json={"email": "ahmed.elfellah@workadapt.demo", "password": MOT_DE_PASSE},
    )
    assert compte.status_code == 200, compte.text

    reponse = client.post(
        "/api/v1/profil/entretien",
        json={"answers": {"daily": REPONSE_CONCRETE}, "statuses": {}},
        headers={"Authorization": f"Bearer {compte.json()['access_token']}"},
    )

    assert reponse.status_code in (403, 404), reponse.text


# --------------------------------------------------------------------------
# Relance contextuelle
# --------------------------------------------------------------------------


def test_la_relance_est_proposee_par_le_serveur(session) -> None:
    """La relance est demandée au serveur, qui décide et répond."""
    seed(session, MOT_DE_PASSE)

    reponse = client.post(
        "/api/v1/profil/entretien/relance",
        json={"theme": "daily", "reponse": "Je fais beaucoup de choses, ca depend des jours."},
        headers=connexion(),
    )

    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert corps["theme"] == "daily"
    assert corps["relance"] == 1
    assert corps["max_relances"] == 2
    assert corps["question"]
    # La question proposée porte son étiquette : elle ne se fait jamais
    # passer pour une analyse.
    assert corps["source"] in ("deterministe", "agent")
    assert corps["libelle"]


def test_le_nombre_de_relances_est_compte_par_le_serveur(session) -> None:
    """Le compteur du serveur fait foi : la troisième relance est refusée."""
    seed(session, MOT_DE_PASSE)
    entetes = connexion()

    for _ in range(2):
        reponse = client.post(
            "/api/v1/profil/entretien/relance",
            json={"theme": "daily", "reponse": "Reponse declarative."},
            headers=entetes,
        )
        assert reponse.status_code == 200, reponse.text

    refus = client.post(
        "/api/v1/profil/entretien/relance",
        json={"theme": "daily", "reponse": "Reponse declarative."},
        headers=entetes,
    )

    assert refus.status_code == 200, refus.text
    corps = refus.json()
    assert corps["code_erreur"] == "TROP_DE_RELANCES"
    assert corps["question"] is None


def test_un_theme_inconnu_est_refuse(session) -> None:
    """Une relance sur un thème hors questionnaire est refusée."""
    seed(session, MOT_DE_PASSE)

    reponse = client.post(
        "/api/v1/profil/entretien/relance",
        json={"theme": "theme_inconnu", "reponse": "Une reponse."},
        headers=connexion(),
    )

    assert reponse.status_code == 422, reponse.text


def _accorder_transfert_ia(entetes: dict[str, str]) -> None:
    reponse = client.put(
        "/api/v1/profil/consentements",
        json={"ai_transfer": True},
        headers=entetes,
    )
    assert reponse.status_code == 200, reponse.text


def test_la_relance_en_organisation_synthetique_depose_une_charge_synthetique(
    session,
) -> None:
    """Organisation déclarée synthétique : la relance part en charge synthétique."""
    from app.core.config import settings

    assert settings.llm_allow_real_data is False
    seed(session, MOT_DE_PASSE)
    entetes = connexion()
    _accorder_transfert_ia(entetes)

    reponse = client.post(
        "/api/v1/profil/entretien/relance",
        json={"theme": "daily", "reponse": "Reponse declarative."},
        headers=entetes,
    )

    assert reponse.status_code == 200, reponse.text
    session.expire_all()
    travaux = session.scalars(select(AgentJob).where(AgentJob.agent_name == "interviewer")).all()
    assert len(travaux) == 1
    assert travaux[0].payload["donnees_reelles"] is False


def test_la_relance_en_organisation_reelle_ne_se_declare_jamais_synthetique(
    session, monkeypatch
) -> None:
    """Organisation réelle sans ZDR : la charge reste marquée réelle (fail-closed)."""
    from app.core.config import settings

    monkeypatch.setattr(settings, "llm_synthetic_organization_slugs", "")
    seed(session, MOT_DE_PASSE)
    entetes = connexion()
    _accorder_transfert_ia(entetes)

    reponse = client.post(
        "/api/v1/profil/entretien/relance",
        json={"theme": "daily", "reponse": "Reponse declarative."},
        headers=entetes,
    )

    assert reponse.status_code == 200, reponse.text
    session.expire_all()
    travaux = session.scalars(select(AgentJob).where(AgentJob.agent_name == "interviewer")).all()
    assert len(travaux) == 1
    assert travaux[0].payload["donnees_reelles"] is True


def test_la_relance_en_organisation_reelle_avec_zdr_transmet_une_charge_reelle(
    session, monkeypatch
) -> None:
    """Organisation réelle avec ZDR et accord : la charge est marquée réelle."""
    from app.core.config import settings

    monkeypatch.setattr(settings, "llm_synthetic_organization_slugs", "")
    monkeypatch.setattr(settings, "llm_allow_real_data", True)
    seed(session, MOT_DE_PASSE)
    entetes = connexion()
    _accorder_transfert_ia(entetes)

    reponse = client.post(
        "/api/v1/profil/entretien/relance",
        json={"theme": "daily", "reponse": "Reponse declarative."},
        headers=entetes,
    )

    assert reponse.status_code == 200, reponse.text
    session.expire_all()
    travaux = session.scalars(select(AgentJob).where(AgentJob.agent_name == "interviewer")).all()
    assert len(travaux) == 1
    assert travaux[0].payload["donnees_reelles"] is True


def test_l_etat_de_relance_est_lisible_sans_demander(session) -> None:
    """L'interface peut relire l'état d'une relance sans rien déclencher."""
    seed(session, MOT_DE_PASSE)

    avant = client.get("/api/v1/profil/entretien/relance?theme=daily", headers=connexion())
    assert avant.status_code == 200, avant.text
    assert avant.json()["statut"] == "NON_DEMANDE"
    assert avant.json()["question"] is None

    client.post(
        "/api/v1/profil/entretien/relance",
        json={"theme": "daily", "reponse": "Reponse declarative."},
        headers=connexion(),
    )

    apres = client.get("/api/v1/profil/entretien/relance?theme=daily", headers=connexion())
    assert apres.status_code == 200, apres.text
    assert apres.json()["statut"] == "EN_ATTENTE"
    assert apres.json()["relance"] == 1


def test_le_nombre_de_relances_est_trace_dans_l_entretien(session) -> None:
    """Le nombre de relances demandées est conservé avec l'entretien."""
    seed(session, MOT_DE_PASSE)
    entetes = connexion()

    client.post(
        "/api/v1/profil/entretien/relance",
        json={"theme": "daily", "reponse": "Reponse declarative."},
        headers=entetes,
    )
    reponse = client.post(
        "/api/v1/profil/entretien",
        json={
            "answers": {"daily": REPONSE_CONCRETE},
            "statuses": {"daily": "VALIDE"},
            "relances": {"daily": 1},
        },
        headers=entetes,
    )

    assert reponse.status_code == 200, reponse.text
    evenement = session.scalar(
        select(CollectionEvent).where(CollectionEvent.id == reponse.json()["event_id"])
    )
    assert evenement is not None
    assert evenement.payload["relances"] == {"daily": 1}


def test_un_nombre_de_relances_aberrant_est_ignore(session) -> None:
    """Une trace de relances impossible est ramenée à zéro."""
    seed(session, MOT_DE_PASSE)

    reponse = client.post(
        "/api/v1/profil/entretien",
        json={
            "answers": {"daily": REPONSE_CONCRETE},
            "statuses": {"daily": "VALIDE"},
            "relances": {"daily": -4, "theme_inconnu": 3},
        },
        headers=connexion(),
    )

    assert reponse.status_code == 200, reponse.text
    evenement = session.scalar(
        select(CollectionEvent).where(CollectionEvent.id == reponse.json()["event_id"])
    )
    assert evenement is not None
    assert evenement.payload["relances"] == {}
