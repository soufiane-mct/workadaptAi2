"""Collecte permanente : appareils, ingestion du collecteur et restitution.

Les charges utiles reprennent exactement le format que le collecteur local
produit déjà : le collecteur n'est jamais modifié.
"""

from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db.seed import EMPLOYEE_ID, seed
from app.main import app
from app.models import (
    CollectionEvent,
    CollectionRun,
    Consent,
    ConsentEvent,
    DataSource,
    Device,
)
from app.models.enums import CollectionSource, DataSourceStatus

client = TestClient(app)

MOT_DE_PASSE = "Demo2026!"
MOT_DE_PASSE_INSCRIPTION = "MotDePasse2026!"
POSTE = "b76e47ece79d992d"
POSTE_SECOND = "a1b2c3d4e5f60718"

MAINTENANT = datetime.now(UTC)
HIVER = (MAINTENANT - timedelta(days=1)).isoformat()
AVANT_HIVER = (MAINTENANT - timedelta(days=2)).isoformat()


def evenement_collecteur(index: int = 1, **champs: object) -> dict[str, object]:
    """Relevé produit par le collecteur, au format v3."""
    base: dict[str, object] = {
        "event_id": f"{index:064x}",
        "source": "workadapt_agent",
        "schema_version": 3,
        "device_id": POSTE,
        "role": {"declared": "general", "inferred": "general", "confidence": 0.6},
        "event_type": "window_activity",
        "event_start": HIVER,
        "event_end": HIVER,
        "timestamp": HIVER,
        "duration_seconds": 11.056,
        "activity_status": "active",
        "app": {
            "name": "Docker Desktop.exe",
            "pid": 12388,
            "category": "development",
            "tool": "Docker Desktop",
            "vendor": "Docker",
            "domains": ["development", "devops"],
        },
        "document": {"type": None, "extension": None},
        "work_context": {"domains": ["development"], "tasks": ["coding"], "confidence": 0.9},
        "programming_language": "Python",
        "context": {"os": "windows", "screens": 1, "session": "unlocked"},
        "data": {
            "app": "Docker Desktop.exe",
            "title": "",
            "application_category": "development",
        },
        "collected_at": HIVER,
    }
    base.update(champs)
    return base


def connexion_employe() -> dict[str, str]:
    """Session d'un collaborateur de démonstration."""
    reponse = client.post(
        "/api/v1/auth/login",
        json={
            "email": "soufiane.mechta@workadapt.demo",
            "password": MOT_DE_PASSE,
        },
    )
    assert reponse.status_code == 200, reponse.text
    return {"Authorization": f"Bearer {reponse.json()['access_token']}"}


def enregistrer_poste(entetes: dict[str, str], device_id: str = POSTE) -> str:
    """Rattache un poste et renvoie son jeton de synchronisation."""
    reponse = client.post(
        "/api/v1/collecte/appareils",
        json={"device_id": device_id, "label": "Poste de démonstration"},
        headers=entetes,
    )
    assert reponse.status_code == 201, reponse.text
    return str(reponse.json()["sync_token"])


def lot(*evenements: dict[str, object]) -> dict[str, object]:
    return {"schema_version": 3, "events": list(evenements)}


def identifiants_releves(*index: int) -> list[str]:
    """Identifiants des relevés envoyés par le test."""
    return [f"{numero:064x}" for numero in index]


def releves_postes(session, *index: int) -> list[CollectionEvent]:
    """Relevés enregistrés par le test, hors jeu de démonstration.

    Le jeu de démonstration installe déjà un mois de collecte : les tests
    d'ingestion portent sur leurs propres relevés, identifiés par leur
    `event_id`.
    """
    return list(
        session.scalars(
            select(CollectionEvent).where(
                CollectionEvent.event_id.in_(identifiants_releves(*index))
            )
        ).all()
    )


# --- Appareils --------------------------------------------------------------


def test_poste_rattache_livre_un_jeton_de_synchronisation(session) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = connexion_employe()

    reponse = client.post(
        "/api/v1/collecte/appareils",
        json={"device_id": POSTE, "label": "Poste de démonstration"},
        headers=entetes,
    )

    assert reponse.status_code == 201
    corps = reponse.json()
    assert corps["device_id"] == POSTE
    assert corps["sync_token"]

    appareil = session.scalar(select(Device))
    assert appareil is not None
    assert appareil.employee_id == EMPLOYEE_ID


def test_jeton_de_synchronisation_n_est_pas_stocke_en_clair(session) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = connexion_employe()

    jeton = enregistrer_poste(entetes)

    appareil = session.scalar(select(Device))
    assert appareil is not None
    assert appareil.sync_token_hash != jeton
    assert len(appareil.sync_token_hash) == 64


def test_meme_poste_ne_peut_pas_etre_rattache_a_un_autre_compte(session, valider) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = connexion_employe()
    enregistrer_poste(entetes)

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
    assert inscription.status_code == 201, inscription.text
    valider("yanis.benali@workadapt.demo")
    jeton_employe = inscription.json()["access_token"]

    reponse = client.post(
        "/api/v1/collecte/appareils",
        json={"device_id": POSTE},
        headers={"Authorization": f"Bearer {jeton_employe}"},
    )

    assert reponse.status_code == 409
    assert "autre compte" in reponse.json()["detail"]


def test_espace_collecte_reserve_aux_collaborateurs(session) -> None:
    seed(session, MOT_DE_PASSE)
    connexion = client.post(
        "/api/v1/auth/login",
        json={"email": "kawtar.souiyah@workadapt.demo", "password": MOT_DE_PASSE},
    )

    reponse = client.get(
        "/api/v1/collecte/evenements",
        headers={"Authorization": f"Bearer {connexion.json()['access_token']}"},
    )

    assert reponse.status_code == 403


# --- Ingestion --------------------------------------------------------------


def test_ingestion_enregistre_les_releves_du_collecteur(session) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = connexion_employe()
    jeton = enregistrer_poste(entetes)

    reponse = client.post(
        "/api/v1/collecte/evenements",
        json=lot(evenement_collecteur(1), evenement_collecteur(2)),
        headers={"Authorization": f"Bearer {jeton}"},
    )

    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert corps["received"] == 2
    assert corps["accepted"] == 2
    assert corps["duplicates"] == 0
    assert corps["rejected"] == 0

    assert len(releves_postes(session, 1, 2)) == 2


def test_releve_est_attribue_au_collaborateur_et_non_au_client(session) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = connexion_employe()
    jeton = enregistrer_poste(entetes)

    client.post(
        "/api/v1/collecte/evenements",
        json=lot(evenement_collecteur(1)),
        headers={"Authorization": f"Bearer {jeton}"},
    )

    evenement = session.scalar(
        select(CollectionEvent).where(
            CollectionEvent.event_id == evenement_collecteur(1)["event_id"]
        )
    )
    assert evenement is not None
    assert evenement.employee_id == EMPLOYEE_ID
    assert evenement.source == CollectionSource.COLLECTOR


def test_ingestion_deduplique_un_rejeu(session) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = connexion_employe()
    jeton = enregistrer_poste(entetes)
    charge = lot(evenement_collecteur(1))

    client.post(
        "/api/v1/collecte/evenements", json=charge, headers={"Authorization": f"Bearer {jeton}"}
    )
    reponse = client.post(
        "/api/v1/collecte/evenements", json=charge, headers={"Authorization": f"Bearer {jeton}"}
    )

    assert reponse.json()["accepted"] == 0
    assert reponse.json()["duplicates"] == 1
    assert len(releves_postes(session, 1)) == 1


def test_deux_collaborateurs_ingerent_le_meme_lot(session, valider) -> None:
    """La déduplication est propre à chaque collaborateur.

    L'identifiant d'un relevé est calculé par le collecteur à partir du seul
    contenu du fait observé (application, titre, instant) : ni le poste, ni la
    personne n'y figurent. Deux collaborateurs peuvent donc produire le même
    identifiant pour deux faits réellement distincts — aucun des deux ne doit
    perdre ses observations.
    """
    seed(session, MOT_DE_PASSE)
    entetes = connexion_employe()
    jeton_poste = enregistrer_poste(entetes)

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
    assert inscription.status_code == 201, inscription.text
    valider("yanis.benali@workadapt.demo")
    jeton_session = inscription.json()["access_token"]
    entetes_second = {"Authorization": f"Bearer {jeton_session}"}
    consentement = client.put(
        "/api/v1/profil/consentements",
        json={"collect": True, "reason": "Recette de test : collecte autorisée"},
        headers=entetes_second,
    )
    assert consentement.status_code == 200, consentement.text
    jeton_poste_second = enregistrer_poste(entetes_second, device_id=POSTE_SECOND)

    # Le même fait observé par deux postes : l'identifiant du relevé ne
    # dépend que du contenu observé, ni de la personne ni du poste.
    charge = lot(evenement_collecteur(1), evenement_collecteur(2))
    charge_second = lot(
        evenement_collecteur(1, device_id=POSTE_SECOND),
        evenement_collecteur(2, device_id=POSTE_SECOND),
    )

    premier = client.post(
        "/api/v1/collecte/evenements",
        json=charge,
        headers={"Authorization": f"Bearer {jeton_poste}"},
    )
    second = client.post(
        "/api/v1/collecte/evenements",
        json=charge_second,
        headers={"Authorization": f"Bearer {jeton_poste_second}"},
    )

    assert premier.status_code == 200, premier.text
    assert second.status_code == 200, second.text
    assert premier.json()["accepted"] == 2
    assert second.json()["accepted"] == 2
    assert second.json()["duplicates"] == 0
    assert second.json()["rejected"] == 0

    # Les deux faits existent, chacun pour son collaborateur.
    session.expire_all()
    evenements = releves_postes(session, 1, 2)
    assert len(evenements) == 4
    assert {evenement.employee_id for evenement in evenements} == {
        EMPLOYEE_ID,
        "emp-0002",
    }

    # Chaque collaborateur retrouve ses propres observations, et rien d'autre.
    fil_premier = client.get("/api/v1/collecte/evenements", headers=entetes)
    fil_second = client.get("/api/v1/collecte/evenements", headers=entetes_second)
    assert fil_premier.status_code == 200
    assert fil_second.status_code == 200
    assert fil_second.json()

    # Le rejeu reste un doublon, pour chacun.
    rejeu = client.post(
        "/api/v1/collecte/evenements",
        json=charge_second,
        headers={"Authorization": f"Bearer {jeton_poste_second}"},
    )
    assert rejeu.json()["accepted"] == 0
    assert rejeu.json()["duplicates"] == 2


def test_le_retrait_du_consentement_revoque_le_jeton_du_poste(session) -> None:
    """Le retrait du consentement arrête la collecte immédiatement.

    Les jetons de synchronisation des postes sont révoqués : le poste ne
    peut plus émettre, et aucune donnée n'est supprimée.
    """
    seed(session, MOT_DE_PASSE)
    entetes = connexion_employe()
    jeton = enregistrer_poste(entetes)

    reponse = client.put(
        "/api/v1/profil/consentements",
        json={"collect": False, "reason": "Retrait du consentement"},
        headers=entetes,
    )
    assert reponse.status_code == 200

    ingestion = client.post(
        "/api/v1/collecte/evenements",
        json=lot(evenement_collecteur(1)),
        headers={"Authorization": f"Bearer {jeton}"},
    )

    assert ingestion.status_code == 401
    assert len(releves_postes(session, 1)) == 0


def test_ingestion_refusee_sans_consentement_de_collecte(session) -> None:
    """Un poste enregistré pendant une suspension est refusé à l'ingestion.

    Le garde-fou du serveur reste actif même si un jeton valide existe : c'est
    le consentement qui décide, jamais le jeton.
    """
    seed(session, MOT_DE_PASSE)
    entetes = connexion_employe()
    client.put(
        "/api/v1/profil/consentements",
        json={"collect": False, "reason": "Suspension en cours"},
        headers=entetes,
    )
    jeton = enregistrer_poste(entetes)

    ingestion = client.post(
        "/api/v1/collecte/evenements",
        json=lot(evenement_collecteur(1)),
        headers={"Authorization": f"Bearer {jeton}"},
    )

    assert ingestion.status_code == 403
    assert "désactivée" in ingestion.json()["detail"]
    assert len(releves_postes(session, 1)) == 0


def test_ingestion_refusee_avec_un_jeton_inconnu() -> None:
    reponse = client.post(
        "/api/v1/collecte/evenements",
        json=lot(evenement_collecteur(1)),
        headers={"Authorization": "Bearer jeton-de-synchronisation-inconnu"},
    )

    assert reponse.status_code == 401


def test_ingestion_sans_jeton_refusee() -> None:
    reponse = client.post("/api/v1/collecte/evenements", json=lot(evenement_collecteur(1)))

    assert reponse.status_code == 401


def test_ingestion_rejette_un_appareil_different(session) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = connexion_employe()
    jeton = enregistrer_poste(entetes)

    reponse = client.post(
        "/api/v1/collecte/evenements",
        json=lot(evenement_collecteur(1, device_id="autre-poste")),
        headers={"Authorization": f"Bearer {jeton}"},
    )

    assert reponse.status_code == 200
    corps = reponse.json()
    assert corps["rejected"] == 1
    assert corps["accepted"] == 0
    assert corps["reasons"]


def test_evenement_inconnu_du_referentiel_ne_produit_pas_de_competence(session) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = connexion_employe()
    jeton = enregistrer_poste(entetes)
    evenement = evenement_collecteur(1)
    evenement["app"] = {"name": "Notepad.exe", "tool": "Notepad"}

    client.post(
        "/api/v1/collecte/evenements",
        json=lot(evenement),
        headers={"Authorization": f"Bearer {jeton}"},
    )

    evenement_enregistre = session.scalar(
        select(CollectionEvent).where(
            CollectionEvent.event_id == evenement_collecteur(1)["event_id"]
        )
    )
    assert evenement_enregistre is not None
    assert evenement_enregistre.skill_codes == []


def test_outil_connu_produit_la_competence_suivie(session) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = connexion_employe()
    jeton = enregistrer_poste(entetes)

    client.post(
        "/api/v1/collecte/evenements",
        json=lot(evenement_collecteur(1)),
        headers={"Authorization": f"Bearer {jeton}"},
    )

    evenement = session.scalar(
        select(CollectionEvent).where(
            CollectionEvent.event_id == evenement_collecteur(1)["event_id"]
        )
    )
    assert evenement is not None
    assert evenement.skill_codes == ["docker"]


def test_libelle_et_detail_sont_en_francais(session) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = connexion_employe()
    jeton = enregistrer_poste(entetes)

    client.post(
        "/api/v1/collecte/evenements",
        json=lot(evenement_collecteur(1)),
        headers={"Authorization": f"Bearer {jeton}"},
    )

    evenement = session.scalar(
        select(CollectionEvent).where(
            CollectionEvent.event_id == evenement_collecteur(1)["event_id"]
        )
    )
    assert evenement is not None
    assert "Docker Desktop" in evenement.label
    assert "activité" in evenement.label
    assert "évaluation" in evenement.detail
    assert "window_activity" not in evenement.detail


def test_execution_de_collecte_est_tracee(session) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = connexion_employe()
    jeton = enregistrer_poste(entetes)

    client.post(
        "/api/v1/collecte/evenements",
        json=lot(evenement_collecteur(1), evenement_collecteur(2)),
        headers={"Authorization": f"Bearer {jeton}"},
    )

    # L'exécution la plus récente est celle de l'ingestion en cours.
    execution = session.scalars(
        select(CollectionRun).order_by(CollectionRun.started_at.desc())
    ).first()
    assert execution is not None
    assert execution.employee_id == EMPLOYEE_ID
    assert execution.events_count == 2
    assert execution.finished_at is not None
    assert execution.sources_used == ["COLLECTOR"]


def test_source_collecteur_est_mise_a_jour(session) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = connexion_employe()
    jeton = enregistrer_poste(entetes)

    avant = session.scalar(
        select(DataSource).where(
            DataSource.employee_id == EMPLOYEE_ID,
            DataSource.code == CollectionSource.COLLECTOR,
        )
    )
    assert avant is not None
    records_avant = avant.records

    client.post(
        "/api/v1/collecte/evenements",
        json=lot(evenement_collecteur(1)),
        headers={"Authorization": f"Bearer {jeton}"},
    )

    session.expire_all()
    source = session.scalar(
        select(DataSource).where(
            DataSource.employee_id == EMPLOYEE_ID,
            DataSource.code == CollectionSource.COLLECTOR,
        )
    )
    assert source is not None
    assert source.status == DataSourceStatus.CONNECTED
    assert source.records == records_avant + 1
    assert source.last_sync is not None


# --- Restitution ------------------------------------------------------------


def test_fil_agrege_par_outil_et_par_jour(session) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = connexion_employe()
    jeton = enregistrer_poste(entetes)

    client.post(
        "/api/v1/collecte/evenements",
        json=lot(
            evenement_collecteur(1),
            evenement_collecteur(2, duration_seconds=600.0),
            evenement_collecteur(
                3,
                event_start=AVANT_HIVER,
                event_end=AVANT_HIVER,
                timestamp=AVANT_HIVER,
                collected_at=AVANT_HIVER,
            ),
        ),
        headers={"Authorization": f"Bearer {jeton}"},
    )

    reponse = client.get("/api/v1/collecte/evenements", headers=entetes)

    assert reponse.status_code == 200
    fil = reponse.json()
    # Le fil regroupe les relevés par outil et par jour : les deux relevés du
    # jour forment une seule observation.
    jour = datetime.fromisoformat(HIVER).date().isoformat()
    observations = [
        observation for observation in fil if observation["id"] == f"obs-docker-desktop-{jour}"
    ]
    assert len(observations) == 1
    premier = observations[0]
    assert "Docker Desktop" in premier["label"]
    assert "10 min" in premier["label"]
    assert premier["skill_codes"] == ["docker"]
    assert premier["observed"] is True
    assert premier["source"] == "COLLECTOR"
    assert premier["type"] == "APP_USAGE"


def test_fil_ne_contient_que_les_releves_du_collaborateur(session, valider) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = connexion_employe()
    jeton = enregistrer_poste(entetes)
    client.post(
        "/api/v1/collecte/evenements",
        json=lot(evenement_collecteur(1)),
        headers={"Authorization": f"Bearer {jeton}"},
    )

    # Un second collaborateur ne voit rien du premier.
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
    jeton_employe = inscription.json()["access_token"]

    reponse = client.get(
        "/api/v1/collecte/evenements",
        headers={"Authorization": f"Bearer {jeton_employe}"},
    )

    assert reponse.status_code == 200
    assert reponse.json() == []


def test_execution_et_source_sont_restituees(session) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = connexion_employe()
    jeton = enregistrer_poste(entetes)
    client.post(
        "/api/v1/collecte/evenements",
        json=lot(evenement_collecteur(1)),
        headers={"Authorization": f"Bearer {jeton}"},
    )

    executions = client.get("/api/v1/collecte/executions", headers=entetes)
    sources = client.get("/api/v1/collecte/sources", headers=entetes)

    assert executions.status_code == 200
    assert executions.json()[0]["events_count"] == 1
    assert sources.status_code == 200
    assert any(source["code"] == "COLLECTOR" for source in sources.json())


def test_consentement_suspend_puis_retablit_la_collecte(session) -> None:
    """La suspension arrête l'émission, le rétablissement la réautorise.

    Le retrait du consentement révoque le jeton du poste : l'émission s'arrête
    immédiatement (`401`). Au rétablissement, le poste doit être réenregistré
    pour obtenir un nouveau jeton : l'autorisation d'émettre reste toujours
    explicite.
    """
    seed(session, MOT_DE_PASSE)
    entetes = connexion_employe()
    jeton = enregistrer_poste(entetes)

    client.put(
        "/api/v1/profil/consentements",
        json={"collect": False},
        headers=entetes,
    )
    refus = client.post(
        "/api/v1/collecte/evenements",
        json=lot(evenement_collecteur(1)),
        headers={"Authorization": f"Bearer {jeton}"},
    )
    assert refus.status_code == 401

    client.put(
        "/api/v1/profil/consentements",
        json={"collect": True},
        headers=entetes,
    )
    nouveau_jeton = enregistrer_poste(entetes)
    acceptation = client.post(
        "/api/v1/collecte/evenements",
        json=lot(evenement_collecteur(1)),
        headers={"Authorization": f"Bearer {nouveau_jeton}"},
    )

    assert acceptation.status_code == 200
    assert acceptation.json()["accepted"] == 1


def test_changement_de_consentement_est_trace(session) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = connexion_employe()

    client.put(
        "/api/v1/profil/consentements",
        json={"collect": False, "reason": "Pause demandée"},
        headers=entetes,
    )

    evenement = session.scalar(select(ConsentEvent).order_by(ConsentEvent.changed_at.desc()))
    consentement = session.scalar(select(Consent).where(Consent.employee_id == EMPLOYEE_ID))
    assert evenement is not None
    assert evenement.collect is False
    assert evenement.reason == "Pause demandée"
    assert consentement is not None
    assert consentement.collect is False


def test_evenements_recents_sont_visibles_par_date(session) -> None:
    """Le fil porte sur les quatorze derniers jours : un relevé récent reste visible."""
    seed(session, MOT_DE_PASSE)
    entetes = connexion_employe()
    jeton = enregistrer_poste(entetes)

    client.post(
        "/api/v1/collecte/evenements",
        json=lot(evenement_collecteur(1)),
        headers={"Authorization": f"Bearer {jeton}"},
    )

    reponse = client.get("/api/v1/collecte/evenements", headers=entetes)

    assert reponse.status_code == 200
    fil = reponse.json()
    jour = datetime.fromisoformat(HIVER).date().isoformat()
    assert any(observation["id"] == f"obs-docker-desktop-{jour}" for observation in fil)
