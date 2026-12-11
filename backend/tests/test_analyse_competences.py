"""Analyse des compétences : exposition, déclaration, et non-régression.

Ces tests portent la règle centrale du produit : **une activité observée ne
prouve jamais une maîtrise**. Une exposition crée au mieux un placeholder
« non évalué » et un écart sans déficit ; elle ne modifie jamais un niveau,
une confiance, une source ou une date d'évaluation déjà posés.
"""

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.db.seed import EMPLOYEE_ID, SKILLS, seed
from app.main import app
from app.models import (
    CollectionEvent,
    Consent,
    ConsentEvent,
    Device,
    EmployeeProfile,
    Notification,
    Skill,
    SkillEstimate,
    SkillEstimateHistory,
    SkillGap,
    TrainingRequest,
    User,
)
from app.models.enums import (
    AppNotificationType,
    CollectionSource,
    GapBasis,
    GapLifecycle,
    SkillChangeCause,
    SkillSource,
)
from app.services import analysis

client = TestClient(app)

MOT_DE_PASSE = "Demo2026!"
CHEMIN_CONNAISSANCE = Path(__file__).resolve().parents[1] / "app" / "data" / "knowledge.json"

# Un second collaborateur, sans jeu de démonstration : c'est lui qui permet
# d'observer ce que l'analyse crée sur un profil vierge.
EMPLOYEE_NEUR = "emp-0002"


def creer_employe_neuf(session, employee_id: str = EMPLOYEE_NEUR) -> EmployeeProfile:
    """Crée un collaborateur sans estimation ni écart préalable."""
    compte = User(
        email=f"{employee_id}@workadapt.test",
        password_hash="x",
        role="EMPLOYEE",
        role_source="ADMIN",
        employee_id=employee_id,
        full_name="Collaborateur Test",
        department="Ingénierie",
    )
    session.add(compte)
    session.flush()
    profil = EmployeeProfile(
        user_id=compte.id,
        employee_id=employee_id,
        first_name="Collaborateur",
        last_name="Test",
        email=f"{employee_id}@workadapt.test",
        department="Ingénierie",
        job_title="Développeur",
        domain="DEV",
        tools=[],
        goals=None,
        cv=None,
        past_trainings=[],
        preferences={},
    )
    session.add(profil)
    session.commit()
    session.refresh(profil)
    return profil


def estimation_de(session, employee_id: str, code: str) -> SkillEstimate:
    """Estimation courante d'un collaborateur pour une compétence."""
    ligne = session.scalar(
        select(SkillEstimate)
        .join(Skill, Skill.id == SkillEstimate.skill_id)
        .where(SkillEstimate.employee_id == employee_id, Skill.code == code)
    )
    assert ligne is not None, f"estimation absente : {code}"
    return ligne


def connexion_employe() -> dict[str, str]:
    """Session d'un collaborateur de démonstration."""
    reponse = client.post(
        "/api/v1/auth/login",
        json={"email": "soufiane.mechta@workadapt.demo", "password": MOT_DE_PASSE},
    )
    assert reponse.status_code == 200, reponse.text
    return {"Authorization": f"Bearer {reponse.json()['access_token']}"}


def connexion_manager() -> dict[str, str]:
    """Session de l'encadrant de démonstration."""
    reponse = client.post(
        "/api/v1/auth/login",
        json={"email": "ahmed.elfellah@workadapt.demo", "password": MOT_DE_PASSE},
    )
    assert reponse.status_code == 200, reponse.text
    return {"Authorization": f"Bearer {reponse.json()['access_token']}"}


def ecart_par_code(entetes: dict[str, str], code: str) -> str:
    """Identifiant de l'écart d'une compétence du collaborateur connecté."""
    reponse = client.get("/api/v1/profil/ecarts", headers=entetes)
    assert reponse.status_code == 200, reponse.text
    for item in reponse.json():
        if item["skill_code"] == code:
            return str(item["id"])
    raise AssertionError(f"écart {code} introuvable")


def unites_parcours(request_id: str, entetes: dict[str, str]) -> list[dict]:
    """Unités réelles du parcours, lues dans le curriculum du serveur."""
    reponse = client.get(f"/api/v1/formations/demandes/{request_id}/programme", headers=entetes)
    assert reponse.status_code == 200, reponse.text
    contenu = reponse.json()["content"]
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


def ecart_de(session, employee_id: str, code: str, basis: GapBasis) -> SkillGap:
    """Écart d'une base donnée pour un couple collaborateur / compétence."""
    ligne = session.scalar(
        select(SkillGap)
        .join(Skill, Skill.id == SkillGap.skill_id)
        .where(
            SkillGap.employee_id == employee_id,
            Skill.code == code,
            SkillGap.basis == basis,
        )
    )
    assert ligne is not None, f"écart {basis} absent : {code}"
    return ligne


# --- Exposition ------------------------------------------------------------


def test_exposition_ne_modifie_pas_une_estimation_existante(session) -> None:
    """Observer un outil ne fait ni monter ni redescendre un niveau."""
    seed(session, MOT_DE_PASSE)
    avant = estimation_de(session, EMPLOYEE_ID, "docker")
    niveau_avant = avant.level
    confiance_avant = avant.confidence
    source_avant = avant.source
    evalue_avant = avant.last_assessed_at

    analysis.exposer(session, EMPLOYEE_ID, ["docker"])
    session.commit()

    apres = estimation_de(session, EMPLOYEE_ID, "docker")
    assert apres.level == niveau_avant
    assert apres.confidence == confiance_avant
    assert apres.source == source_avant
    assert apres.last_assessed_at == evalue_avant
    assert apres.source != SkillSource.EXPOSITION


def test_exposition_ne_cree_aucune_ligne_d_historique(session) -> None:
    """Une exposition n'est pas une évolution : elle ne laisse pas d'historique."""
    seed(session, MOT_DE_PASSE)
    avant = session.scalar(select(func.count()).select_from(SkillEstimateHistory)) or 0

    analysis.exposer(session, EMPLOYEE_ID, ["docker", "git"])
    session.commit()

    apres = session.scalar(select(func.count()).select_from(SkillEstimateHistory)) or 0
    assert apres == avant


def test_exposition_cree_un_placeholder_non_evalue(session) -> None:
    """Sans estimation préalable, l'exposition pose un placeholder explicite."""
    seed(session, MOT_DE_PASSE)
    creer_employe_neuf(session)

    analysis.exposer(session, EMPLOYEE_NEUR, ["docker"])
    session.commit()

    estimation = estimation_de(session, EMPLOYEE_NEUR, "docker")
    assert estimation.level == analysis.NIVEAU_NON_EVALUE
    assert estimation.source == SkillSource.EXPOSITION
    assert estimation.confidence == analysis.CONFIANCE_EXPOSITION
    assert estimation.last_assessed_at is None
    assert analysis.est_evalue(estimation) is False
    assert analysis.niveau_affiche(estimation) is None


def test_exposition_ne_cree_pas_de_deficit_numerique(session) -> None:
    """L'écart d'exposition porte un déficit nul et une base explicite."""
    seed(session, MOT_DE_PASSE)
    creer_employe_neuf(session)

    analysis.exposer(session, EMPLOYEE_NEUR, ["docker"])
    session.commit()
    session.refresh(ecart_de(session, EMPLOYEE_NEUR, "docker", GapBasis.EXPOSITION))

    ecart = ecart_de(session, EMPLOYEE_NEUR, "docker", GapBasis.EXPOSITION)
    assert ecart.basis == GapBasis.EXPOSITION
    assert ecart.gap == 0
    assert ecart.current_level == analysis.NIVEAU_NON_EVALUE
    assert ecart.confidence == analysis.CONFIANCE_EXPOSITION


def test_exposition_ne_duplique_pas_un_ecart_verifie(session) -> None:
    """Un déficit vérifié reste le seul déficit : l'exposition n'en ajoute pas."""
    seed(session, MOT_DE_PASSE)
    creer_employe_neuf(session)
    skill = session.scalar(select(Skill).where(Skill.code == "docker"))
    session.add(
        SkillGap(
            employee_id=EMPLOYEE_NEUR,
            skill_id=skill.id,
            current_level=45,
            target_level=80,
            basis=GapBasis.VERIFIED,
            priority="HIGH",
            confidence=0.7,
            inference="Écart vérifié.",
            sources=["EVALUATION"],
            recommended_formats=[],
            status=GapLifecycle.NOUVEAU,
            detected_at=datetime.now(UTC),
        )
    )
    session.commit()

    analysis.exposer(session, EMPLOYEE_NEUR, ["docker"])
    session.commit()

    expositions = session.scalars(
        select(SkillGap).where(
            SkillGap.employee_id == EMPLOYEE_NEUR,
            SkillGap.basis == GapBasis.EXPOSITION,
        )
    ).all()
    assert expositions == []


def test_une_exposition_cree_une_notification_non_verifiee(session) -> None:
    """La notification dit explicitement que le niveau reste non évalué."""
    seed(session, MOT_DE_PASSE)
    creer_employe_neuf(session)

    analysis.exposer(session, EMPLOYEE_NEUR, ["docker"])
    session.commit()

    notifications = session.scalars(
        select(Notification).where(
            Notification.employee_id == EMPLOYEE_NEUR,
            Notification.type == AppNotificationType.SKILL_EXPOSED,
        )
    ).all()
    assert len(notifications) == 1
    assert "non évalué" in notifications[0].message


# --- Déclaration ------------------------------------------------------------


def test_declaration_cree_une_estimation_datee_et_un_ecart_verifie(session) -> None:
    """Une déclaration produit un écart chiffré, mais jamais une évaluation."""
    seed(session, MOT_DE_PASSE)
    creer_employe_neuf(session)

    analysis.declarer(session, EMPLOYEE_NEUR, ["Docker"])
    session.commit()

    estimation = estimation_de(session, EMPLOYEE_NEUR, "docker")
    assert estimation.source == SkillSource.DECLARED
    assert estimation.level == analysis.NIVEAU_DECLARE
    assert estimation.last_assessed_at is not None

    ecart = ecart_de(session, EMPLOYEE_NEUR, "docker", GapBasis.VERIFIED)
    assert ecart.gap == estimation.target - estimation.level


def test_declaration_ne_reecrit_pas_une_estimation_verifiee(session) -> None:
    """Une estimation observée, évaluée ou certifiée survit à la déclaration."""
    seed(session, MOT_DE_PASSE)
    avant = estimation_de(session, EMPLOYEE_ID, "docker")

    analysis.declarer(session, EMPLOYEE_ID, ["Docker"])
    session.commit()

    apres = estimation_de(session, EMPLOYEE_ID, "docker")
    assert apres.level == avant.level
    assert apres.source == avant.source
    assert apres.confidence == avant.confidence


def test_declaration_ne_degrade_pas_une_competence_certifiee(session) -> None:
    """Une compétence certifiée n'est jamais reclassée en simple déclaration."""
    seed(session, MOT_DE_PASSE)
    estimation = estimation_de(session, EMPLOYEE_ID, "git")
    estimation.source = SkillSource.CERTIFIED
    estimation.level = 88
    estimation.confidence = 0.95
    session.commit()

    analysis.declarer(session, EMPLOYEE_ID, ["Git"])
    session.commit()

    apres = estimation_de(session, EMPLOYEE_ID, "git")
    assert apres.source == SkillSource.CERTIFIED
    assert apres.level == 88


# --- API : niveau non évalué ------------------------------------------------


def test_l_api_expose_un_niveau_non_evalue_pour_une_exposition(session) -> None:
    """L'API renvoie `level = null` quand la compétence n'est pas évaluée."""
    seed(session, MOT_DE_PASSE)
    creer_employe_neuf(session)
    analysis.exposer(session, EMPLOYEE_NEUR, ["docker"])
    session.commit()

    from app.services.skills import competences_du_collaborateur

    services = competences_du_collaborateur(session, EMPLOYEE_NEUR)
    docker = next(skill for skill in services if skill.code == "docker")
    assert docker.level is None
    assert docker.evaluated is False
    assert docker.source == SkillSource.EXPOSITION


def test_l_api_expose_les_niveaux_verifies_tels_ils_sont(session) -> None:
    """Un niveau observé reste affiché, mais il n'est pas compté comme évalué.

    Correction du constat C6 : le niveau du seed est `OBSERVED`, pas
    `ASSESSED`. Il reste affiché tel qu'il est — jamais masqué — mais
    `evaluated` doit dire faux : une observation n'a jamais vérifié une
    maîtrise, et l'interface ne doit pas présenter un niveau observé comme
    un niveau validé par une épreuve.
    """
    seed(session, MOT_DE_PASSE)

    from app.services.skills import competences_du_collaborateur

    services = competences_du_collaborateur(session, EMPLOYEE_ID)
    docker = next(skill for skill in services if skill.code == "docker")
    assert docker.level == 45
    assert docker.source == SkillSource.OBSERVED
    assert docker.evaluated is False


def test_une_exposition_ne_permet_pas_de_demander_une_formation(session) -> None:
    """Une exposition n'est pas un déficit : elle ne justifie aucun parcours."""
    seed(session, MOT_DE_PASSE)
    creer_employe_neuf(session)
    analysis.exposer(session, EMPLOYEE_NEUR, ["docker"])
    session.commit()
    ecart = ecart_de(session, EMPLOYEE_NEUR, "docker", GapBasis.EXPOSITION)

    from app.services.training import UnknownGap, demander_formation

    with pytest.raises(UnknownGap):
        demander_formation(
            session,
            employee_id=EMPLOYEE_NEUR,
            gap_id=ecart.id,
            format="PRACTICAL",
        )


# --- Non-régression formation et évaluation --------------------------------


def test_la_fin_de_formation_ne_redescend_pas_un_niveau_verifie(session) -> None:
    """Une fin de parcours ne dégrade jamais un niveau déjà atteint.

    Le collaborateur de démonstration est certifié à 90/100 sur Docker : le
    parcours se clôt à un niveau plus bas (l'écart calculé par le
    curriculum), et le niveau certifié doit être conservé tel quel.
    """
    seed(session, MOT_DE_PASSE)
    estimation = estimation_de(session, EMPLOYEE_ID, "docker")
    estimation.level = 90
    estimation.source = SkillSource.CERTIFIED
    estimation.confidence = 0.95
    session.commit()

    entetes = connexion_employe()
    demande = client.post(
        "/api/v1/formations/demandes",
        json={
            "gap_id": ecart_par_code(entetes, "docker"),
            "format": "PRACTICAL",
            "justification": "Mise à niveau Docker.",
        },
        headers=entetes,
    )
    assert demande.status_code == 201, demande.text
    identifiant = demande.json()["id"]

    client.post(
        f"/api/v1/formations/demandes/{identifiant}/decision",
        json={"decision": "APPROVE", "note": "Curriculum validé."},
        headers=connexion_manager(),
    )
    client.post(f"/api/v1/formations/demandes/{identifiant}/demarrer", headers=entetes)
    for unite in unites_parcours(identifiant, entetes):
        reponse = client.post(
            f"/api/v1/formations/demandes/{identifiant}/preuves",
            json=preuve_solide(unite),
            headers=entetes,
        )
        assert reponse.status_code == 200, reponse.text
        client.post(
            f"/api/v1/formations/demandes/{identifiant}/unites/{unite['id']}/terminer",
            headers=entetes,
        )
    client.post(
        f"/api/v1/formations/demandes/{identifiant}/preuve-fin",
        json={
            "proof": (
                "Le dossier de synthèse est rédigé, la carte conceptuelle est "
                "jointe et la restitution orale a été réalisée."
            )
        },
        headers=entetes,
    )
    cloture = client.post(f"/api/v1/formations/demandes/{identifiant}/cloturer", headers=entetes)
    assert cloture.status_code == 200, cloture.text

    session.expire_all()
    apres = estimation_de(session, EMPLOYEE_ID, "docker")
    assert apres.level >= 90
    assert apres.source == SkillSource.CERTIFIED


def test_une_evaluation_cree_une_estimation_absente(session) -> None:
    """Sans estimation préalable, l'évaluation en pose une, datée."""
    seed(session, MOT_DE_PASSE)
    creer_employe_neuf(session)
    skill = session.scalar(select(Skill).where(Skill.code == "docker"))
    ecart = SkillGap(
        employee_id=EMPLOYEE_NEUR,
        skill_id=skill.id,
        current_level=0,
        target_level=80,
        basis=GapBasis.VERIFIED,
        priority="HIGH",
        confidence=0.5,
        inference="Écart vérifié.",
        sources=["EVALUATION"],
        recommended_formats=[],
        status=GapLifecycle.NOUVEAU,
        detected_at=datetime.now(UTC),
    )
    session.add(ecart)
    session.commit()

    from app.services.evaluation import _progression_niveau

    _progression_niveau(
        session,
        employee_id=EMPLOYEE_NEUR,
        skill=skill,
        gap=ecart,
        niveau=64,
        reussi=True,
        event_id="evenement-test",
    )
    session.commit()

    estimation = estimation_de(session, EMPLOYEE_NEUR, "docker")
    assert estimation.level == 64
    assert estimation.source == SkillSource.CERTIFIED
    assert estimation.last_assessed_at is not None


# --- Consentement : révocation, suspension, traçabilité ---------------------


def test_le_retrait_du_consentement_suspend_les_expositions_sans_les_supprimer(
    session,
) -> None:
    """Le retrait arrête l'analyse et révoque le poste, sans rien effacer."""
    seed(session, MOT_DE_PASSE)
    creer_employe_neuf(session)

    from app.services.profile import modifier_consentement

    # Le consentement est d'abord donné, puis retiré : c'est le retrait qui
    # suspend l'analyse.
    modifier_consentement(
        session, EMPLOYEE_NEUR, collect=True, share_with_supervisor=None, raison="Accord"
    )
    analysis.exposer(session, EMPLOYEE_NEUR, ["docker"])
    session.commit()
    ecart_de(session, EMPLOYEE_NEUR, "docker", GapBasis.EXPOSITION)

    modifier_consentement(
        session,
        EMPLOYEE_NEUR,
        collect=False,
        share_with_supervisor=None,
        raison="Retrait du consentement",
    )

    ecart = ecart_de(session, EMPLOYEE_NEUR, "docker", GapBasis.EXPOSITION)
    assert ecart.status == GapLifecycle.SUSPENDU
    assert ecart.gap == 0
    evenements = session.scalars(
        select(CollectionEvent).where(CollectionEvent.employee_id == EMPLOYEE_NEUR)
    ).all()
    assert evenements == []


def test_le_retrait_du_consentement_est_trace(session) -> None:
    """La décision de retrait laisse une trace dans le journal d'audit."""
    seed(session, MOT_DE_PASSE)

    from app.services.profile import modifier_consentement

    modifier_consentement(
        session,
        EMPLOYEE_ID,
        collect=False,
        share_with_supervisor=None,
        raison="Retrait du consentement",
    )

    from app.models import AuditEntry

    entrees = session.scalars(
        select(AuditEntry).where(
            AuditEntry.employee_id == EMPLOYEE_ID,
            AuditEntry.action == "Modification des consentements",
        )
    ).all()
    assert len(entrees) == 1
    assert "suspendue" in entrees[0].detail


def test_le_retablissement_du_consentement_reactive_les_expositions(session) -> None:
    """Le retour du consentement réactive les écarts suspendus."""
    seed(session, MOT_DE_PASSE)
    creer_employe_neuf(session)

    from app.services.profile import modifier_consentement

    modifier_consentement(
        session, EMPLOYEE_NEUR, collect=True, share_with_supervisor=None, raison="Accord"
    )
    analysis.exposer(session, EMPLOYEE_NEUR, ["docker"])
    session.commit()
    modifier_consentement(
        session, EMPLOYEE_NEUR, collect=False, share_with_supervisor=None, raison="Pause"
    )
    modifier_consentement(
        session, EMPLOYEE_NEUR, collect=True, share_with_supervisor=None, raison="Retour"
    )

    ecart = ecart_de(session, EMPLOYEE_NEUR, "docker", GapBasis.EXPOSITION)
    assert ecart.status == GapLifecycle.NOUVEAU


# --- Référentiel ------------------------------------------------------------


def test_knowledge_json_concorde_avec_le_referentiel_du_seed() -> None:
    """Le pack de connaissance est la source canonique du référentiel."""
    packs = json.loads(CHEMIN_CONNAISSANCE.read_text(encoding="utf-8"))
    par_code = {pack["key"]: pack for pack in packs}
    assert set(par_code) == {entree.code for entree in SKILLS}

    for entree in SKILLS:
        pack = par_code[entree.code]
        assert pack["category"] == entree.category, entree.code
        assert pack["target"] == entree.target, entree.code


def test_le_referentiel_du_seed_suit_la_migration_de_bases(session) -> None:
    """Les écarts du jeu de démonstration restent des écarts vérifiés."""
    seed(session, MOT_DE_PASSE)
    bases = set(session.scalars(select(SkillGap.basis).distinct()).all())
    assert bases == {GapBasis.VERIFIED}


def test_les_sources_de_la_declaration_sont_explicites() -> None:
    """Chaque source d'estimation est un cas connu du domaine."""
    assert {source.value for source in SkillSource} == {
        "OBSERVED",
        "DECLARED",
        "ASSESSED",
        "CERTIFIED",
        "EXPOSITION",
    }
    assert {basis.value for basis in GapBasis} == {"VERIFIED", "EXPOSITION"}
    assert GapLifecycle.SUSPENDU.value == "SUSPENDU"


def test_les_faits_de_formation_ne_sont_pas_des_expositions() -> None:
    """Les faits de formation portent leur propre source : ils ne sont pas effacés."""
    assert CollectionSource.TRAINING_COMPLETION != CollectionSource.COLLECTOR
    assert CollectionSource.EVALUATION_RESULT != CollectionSource.COLLECTOR
    assert SkillChangeCause.FORMATION != SkillChangeCause.ACTIVITE_OBSERVEE


# --- Purge volontaire -------------------------------------------------------


def _postes(session, employee_id: str) -> list[Device]:
    return list(session.scalars(select(Device).where(Device.employee_id == employee_id)).all())


def _relever_collecteur(session, employee_id: str, index: int) -> CollectionEvent:
    """Pose un relevé brut de collecteur pour un collaborateur."""
    evenement = CollectionEvent(
        employee_id=employee_id,
        event_id=f"releve-{employee_id}-{index}",
        run_id=None,
        source=CollectionSource.COLLECTOR,
        event_type="APP_USAGE",
        occurred_at=datetime.now(UTC),
        label="Docker Desktop — 12 min d'activité",
        detail="Activité de bureau relevée par le collecteur local.",
        skill_codes=["docker"],
        observed=True,
        confidence=0.9,
        proof="Collecteur local",
        payload={"app": {"tool": "Docker Desktop"}},
    )
    session.add(evenement)
    session.flush()
    return evenement


def test_la_purge_efface_les_donnees_brutes_de_collecte(session) -> None:
    """La purge volontaire efface les relevés du collecteur et leurs dérivés."""
    seed(session, MOT_DE_PASSE)
    creer_employe_neuf(session)
    _relever_collecteur(session, EMPLOYEE_NEUR, 1)
    analysis.exposer(session, EMPLOYEE_NEUR, ["docker"])
    session.commit()

    from app.services.purge import purger_collecte

    rapport = purger_collecte(session, EMPLOYEE_NEUR)

    assert rapport.evenements_supprimes == 1
    assert rapport.ecarts_supprimes == 1
    assert rapport.estimations_supprimees == 1
    evenements = session.scalars(
        select(CollectionEvent).where(CollectionEvent.employee_id == EMPLOYEE_NEUR)
    ).all()
    assert evenements == []
    expositions = session.scalars(
        select(SkillGap).where(
            SkillGap.employee_id == EMPLOYEE_NEUR,
            SkillGap.basis == GapBasis.EXPOSITION,
        )
    ).all()
    assert expositions == []


def test_la_purge_conserve_les_niveaux_verifies_et_les_certificats(session) -> None:
    """La purge ne touche jamais ce qui porte une preuve de maîtrise."""
    seed(session, MOT_DE_PASSE)

    from app.models import Certificate
    from app.services.purge import purger_collecte

    avant_certificats = session.scalar(select(func.count()).select_from(Certificate)) or 0
    avant_demandes = session.scalar(select(func.count()).select_from(TrainingRequest)) or 0
    avant_consentements = session.scalar(select(func.count()).select_from(Consent)) or 0
    avant_evenements_consentement = (
        session.scalar(select(func.count()).select_from(ConsentEvent)) or 0
    )
    avant_historique_verifie = (
        session.scalar(
            select(func.count())
            .select_from(SkillEstimateHistory)
            .where(
                SkillEstimateHistory.cause.in_(
                    (SkillChangeCause.FORMATION, SkillChangeCause.EVALUATION)
                )
            )
        )
        or 0
    )

    rapport = purger_collecte(session, EMPLOYEE_ID)

    assert rapport.estimations_supprimees == 0
    assert rapport.ecarts_supprimes == 0
    assert session.scalar(select(func.count()).select_from(Certificate)) == avant_certificats
    assert session.scalar(select(func.count()).select_from(TrainingRequest)) == avant_demandes
    assert session.scalar(select(func.count()).select_from(Consent)) == avant_consentements
    assert (
        session.scalar(select(func.count()).select_from(ConsentEvent))
        == avant_evenements_consentement
    )
    # L'historique vérifié (formation, évaluation) est conservé : c'est une
    # trace de décision, pas une donnée d'activité.
    assert (
        session.scalar(
            select(func.count())
            .select_from(SkillEstimateHistory)
            .where(
                SkillEstimateHistory.cause.in_(
                    (SkillChangeCause.FORMATION, SkillChangeCause.EVALUATION)
                )
            )
        )
        == avant_historique_verifie
    )
    assert rapport.conservees["certificats"] == avant_certificats
    assert rapport.conservees["consentements"] == avant_consentements
    assert rapport.conservees["historique_verifie"] == avant_historique_verifie


def test_la_purge_est_auditee(session) -> None:
    """Une purge laisse une trace explicite dans le journal d'audit."""
    seed(session, MOT_DE_PASSE)

    from app.models import AuditEntry
    from app.services.purge import purger_collecte

    purger_collecte(session, EMPLOYEE_ID)

    entrees = session.scalars(
        select(AuditEntry).where(
            AuditEntry.employee_id == EMPLOYEE_ID,
            AuditEntry.action == "Purge des données de collecte",
        )
    ).all()
    assert len(entrees) == 1
    assert "conservés" in entrees[0].detail


def test_la_purge_revoque_le_jeton_du_poste(session) -> None:
    """Après la purge, le poste ne peut plus émettre : son jeton est révoqué."""
    seed(session, MOT_DE_PASSE)
    compte = session.scalar(select(User).where(User.email == "soufiane.mechta@workadapt.demo"))
    poste = Device(
        employee_id=EMPLOYEE_ID,
        device_id="poste-a-purger",
        label="Poste",
        sync_token_hash="empreinte",
    )
    session.add(poste)
    session.commit()
    assert compte is not None

    from app.services.purge import purger_collecte

    rapport = purger_collecte(session, EMPLOYEE_ID)

    assert rapport.jetons_revoques == 1
    session.refresh(poste)
    assert poste.sync_token_hash is None
    assert _postes(session, EMPLOYEE_ID)


def test_la_purge_preserve_les_faits_de_formation(session) -> None:
    """Les faits de formation ne sont pas des données de collecte : ils restent."""
    seed(session, MOT_DE_PASSE)

    from app.services.purge import purger_collecte

    avant = (
        session.scalar(
            select(func.count())
            .select_from(CollectionEvent)
            .where(CollectionEvent.source != CollectionSource.COLLECTOR)
        )
        or 0
    )
    purger_collecte(session, EMPLOYEE_ID)
    apres = (
        session.scalar(
            select(func.count())
            .select_from(CollectionEvent)
            .where(CollectionEvent.source != CollectionSource.COLLECTOR)
        )
        or 0
    )
    assert apres == avant


def test_la_purge_est_proposee_par_l_api_et_conserve_les_certificats(session) -> None:
    """L'endpoint de purge est accessible au collaborateur et rend des comptes."""
    seed(session, MOT_DE_PASSE)
    reponse = client.post(
        "/api/v1/auth/login",
        json={"email": "soufiane.mechta@workadapt.demo", "password": MOT_DE_PASSE},
    )
    assert reponse.status_code == 200, reponse.text
    entetes = {"Authorization": f"Bearer {reponse.json()['access_token']}"}

    purge = client.delete("/api/v1/profil/collecte", headers=entetes)

    assert purge.status_code == 200, purge.text
    corps = purge.json()
    assert corps["employee_id"] == EMPLOYEE_ID
    assert corps["conservees"]["certificats"] >= 1
    assert corps["conservees"]["consentements"] >= 1
