"""Collecteur ActivityWatch côté serveur : état, ingestion et arrêt.

L'API locale ActivityWatch est simulée : les tests portent sur le
comportement du serveur (consentement, déduplication, fenêtre de
finalisation, minuterie, arrêt sur retrait ou purge), pas sur le poste.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.db.seed import EMPLOYEE_ID, seed
from app.main import app
from app.models import CollectionEvent, CollectionRun, CollectorState
from app.services import activitywatch

client = TestClient(app)

MOT_DE_PASSE = "Demo2026!"
BUCKET_FENETRE = "aw-watcher-window_DESKTOP-TEST"
BUCKET_AFK = "aw-watcher-afk_DESKTOP-TEST"
DEVICE_ID = f"activitywatch-{EMPLOYEE_ID}"


def connexion_employe() -> dict[str, str]:
    reponse = client.post(
        "/api/v1/auth/login",
        json={"email": "soufiane.mechta@workadapt.demo", "password": MOT_DE_PASSE},
    )
    assert reponse.status_code == 200, reponse.text
    return {"Authorization": f"Bearer {reponse.json()['access_token']}"}


def evenements_faux(maintenant: datetime | None = None) -> dict[str, list[dict[str, Any]]]:
    """Trois relevés ActivityWatch finalisés : deux fenêtres, un statut AFK."""
    now = maintenant or datetime.now(UTC)
    base = now - timedelta(minutes=20)
    fenetres = [
        {
            "timestamp": (base + timedelta(minutes=1)).isoformat(),
            "duration": 30.0,
            "data": {"app": "Docker Desktop.exe", "title": "WorkAdapt - collecte"},
        },
        {
            "timestamp": (base + timedelta(minutes=10)).isoformat(),
            "duration": 45.0,
            "data": {"app": "Code.exe", "title": "activitywatch.py"},
        },
    ]
    afk = [
        {
            "timestamp": base.isoformat(),
            "duration": 300.0,
            "data": {"status": "not-afk"},
        }
    ]
    return {BUCKET_FENETRE: fenetres, BUCKET_AFK: afk}


@pytest.fixture
def faux_aw(monkeypatch):
    """Remplace l'API locale ActivityWatch par un état mutable."""
    etat: dict[str, Any] = {
        "buckets": {
            BUCKET_FENETRE: {"type": "currentwindow"},
            BUCKET_AFK: {"type": "afkstatus"},
            "aw-stopwatch": {"type": "general.stopwatch"},
        },
        "events": {BUCKET_FENETRE: [], BUCKET_AFK: []},
        "disponible": True,
    }

    def lire_buckets() -> dict[str, dict[str, Any]]:
        if not etat["disponible"]:
            raise activitywatch.ActivityWatchIndisponible("connexion refusée")
        return etat["buckets"]

    def lire_evenements(
        bucket_id: str, debut: datetime, fin: datetime
    ) -> list[dict[str, Any]]:
        if not etat["disponible"]:
            raise activitywatch.ActivityWatchIndisponible("connexion refusée")
        return list(etat["events"].get(bucket_id, []))

    monkeypatch.setattr(activitywatch, "lire_buckets", lire_buckets)
    monkeypatch.setattr(activitywatch, "lire_evenements", lire_evenements)
    return etat


def ids_attendus(etat: dict[str, Any]) -> set[str]:
    """Clés normalisées des événements simulés."""
    ids: set[str] = set()
    for bucket_id, events in etat["events"].items():
        for event in events:
            ids.add(activitywatch.create_event_key(bucket_id, event))
    return ids


# --- État et démarrage -------------------------------------------------------


def test_etat_initial_du_collecteur(session, faux_aw) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = connexion_employe()

    reponse = client.get("/api/v1/collecte/collecteur", headers=entetes)
    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert corps["active"] is False
    assert corps["available"] is True
    assert corps["consent"] is True
    assert corps["started_at"] is None
    assert corps["last_sync_at"] is None
    assert corps["last_error"] is None

    faux_aw["disponible"] = False
    indisponible = client.get("/api/v1/collecte/collecteur", headers=entetes)
    assert indisponible.status_code == 200
    assert indisponible.json()["available"] is False


def test_demarrage_refuse_sans_consentement_de_collecte(session, faux_aw) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = connexion_employe()
    retrait = client.put(
        "/api/v1/profil/consentements",
        json={"collect": False, "reason": "Suspension de la collecte"},
        headers=entetes,
    )
    assert retrait.status_code == 200, retrait.text

    reponse = client.post("/api/v1/collecte/collecteur/demarrer", headers=entetes)

    assert reponse.status_code == 409
    assert "consentement" in reponse.json()["detail"].lower()
    session.expire_all()
    assert session.scalar(select(CollectorState)) is None


def test_demarrage_ingere_les_releves_activitywatch(session, faux_aw) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = connexion_employe()
    faux_aw["events"] = evenements_faux()

    reponse = client.post("/api/v1/collecte/collecteur/demarrer", headers=entetes)

    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert corps["active"] is True
    assert corps["available"] is True
    assert corps["consent"] is True
    assert corps["started_at"] is not None
    assert corps["last_sync_at"] is not None
    assert corps["last_error"] is None
    assert corps["device_id"] == DEVICE_ID

    session.expire_all()
    etat = session.scalar(select(CollectorState).where(CollectorState.employee_id == EMPLOYEE_ID))
    assert etat is not None
    assert etat.active is True
    assert etat.device_id == DEVICE_ID

    attendus = ids_attendus(faux_aw)
    evenements = session.scalars(
        select(CollectionEvent).where(CollectionEvent.event_id.in_(attendus))
    ).all()
    assert len(evenements) == 3

    fenetre_active = next(
        evenement
        for evenement in evenements
        if evenement.payload.get("event_type") == "window_activity"
        and evenement.payload.get("activity_status") == "active"
    )
    assert fenetre_active.employee_id == EMPLOYEE_ID
    assert fenetre_active.label.startswith("Docker Desktop")
    assert "30 s" in fenetre_active.label
    assert fenetre_active.skill_codes == ["docker"]
    assert fenetre_active.payload["app"]["tool"] == "Docker Desktop"
    assert fenetre_active.payload["device_id"] == DEVICE_ID
    assert fenetre_active.payload["schema_version"] == 3

    fenetre_isolee = next(
        evenement
        for evenement in evenements
        if evenement.payload.get("event_type") == "window_activity"
        and evenement.payload.get("activity_status") == "unknown"
    )
    assert fenetre_isolee.payload["app"]["tool"] == "Code"

    inactivite = next(
        evenement
        for evenement in evenements
        if evenement.payload.get("event_type") == "idle_status"
    )
    assert inactivite.label == "Inactivité observée sur le poste"
    assert inactivite.payload["data"]["status"] == "not-afk"

    execution = session.scalar(
        select(CollectionRun).where(CollectionRun.id == fenetre_active.run_id)
    )
    assert execution is not None
    assert execution.events_count == 3
    assert execution.status.value == "SUCCESS"

    fil = client.get("/api/v1/collecte/evenements", headers=entetes)
    assert fil.status_code == 200
    assert any("Docker Desktop" in observation["label"] for observation in fil.json())

    arret = client.post("/api/v1/collecte/collecteur/arreter", headers=entetes)
    assert arret.status_code == 200
    assert arret.json()["active"] is False
    assert arret.json()["stopped_at"] is not None

    apres_arret = client.post("/api/v1/collecte/collecteur/synchroniser", headers=entetes)
    assert apres_arret.status_code == 409


def test_demarrage_possible_quand_activitywatch_est_indisponible(session, faux_aw) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = connexion_employe()
    faux_aw["disponible"] = False

    reponse = client.post("/api/v1/collecte/collecteur/demarrer", headers=entetes)

    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert corps["active"] is True
    assert corps["available"] is False
    assert "ActivityWatch indisponible" in corps["last_error"]


# --- Synchronisation, déduplication et fenêtre de finalisation ---------------


def test_synchronisation_deduplique_et_evite_une_execution_vide(session, faux_aw) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = connexion_employe()
    faux_aw["events"] = evenements_faux()
    assert client.post("/api/v1/collecte/collecteur/demarrer", headers=entetes).status_code == 200

    session.expire_all()
    executions_avant = int(
        session.scalar(
            select(func.count()).select_from(CollectionRun).where(
                CollectionRun.employee_id == EMPLOYEE_ID
            )
        )
        or 0
    )

    rejeu = client.post("/api/v1/collecte/collecteur/synchroniser", headers=entetes)

    assert rejeu.status_code == 200, rejeu.text
    corps = rejeu.json()
    assert corps["received"] == 3
    assert corps["accepted"] == 0
    assert corps["duplicates"] == 3
    assert corps["run_id"] is None
    assert "Aucun nouvel événement" in corps["message"]
    session.expire_all()
    assert (
        int(
            session.scalar(
                select(func.count()).select_from(CollectionRun).where(
                    CollectionRun.employee_id == EMPLOYEE_ID
                )
            )
            or 0
        )
        == executions_avant
    )

    nouveau = {
        "timestamp": (datetime.now(UTC) - timedelta(minutes=5)).isoformat(),
        "duration": 12.0,
        "data": {"app": "Git Bash.exe", "title": "git status"},
    }
    faux_aw["events"][BUCKET_FENETRE].append(nouveau)

    reponse = client.post("/api/v1/collecte/collecteur/synchroniser", headers=entetes)

    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert corps["received"] == 4
    assert corps["accepted"] == 1
    assert corps["duplicates"] == 3
    assert corps["rejected"] == 0
    assert corps["run_id"] is not None
    assert corps["last_sync_at"] is not None
    session.expire_all()
    assert (
        int(
            session.scalar(
                select(func.count()).select_from(CollectionRun).where(
                    CollectionRun.employee_id == EMPLOYEE_ID
                )
            )
            or 0
        )
        == executions_avant + 1
    )
    evenement = session.scalar(
        select(CollectionEvent).where(
            CollectionEvent.employee_id == EMPLOYEE_ID,
            CollectionEvent.event_id == activitywatch.create_event_key(
                BUCKET_FENETRE, nouveau
            ),
        )
    )
    assert evenement is not None
    assert evenement.skill_codes == ["git"]


def test_evenement_non_finalise_est_differe(faux_aw) -> None:
    reference = datetime(2026, 12, 22, 12, 0, tzinfo=UTC)
    faux_aw["events"] = {
        BUCKET_FENETRE: [
            {
                # Terminé depuis 19 s : encore dans le délai de finalisation.
                "timestamp": (reference - timedelta(seconds=49)).isoformat(),
                "duration": 30.0,
                "data": {"app": "Docker Desktop.exe", "title": "presque fini"},
            }
        ],
        BUCKET_AFK: [],
    }

    assert activitywatch.collecter_evenements(DEVICE_ID, maintenant=reference) == []

    faux_aw["events"][BUCKET_FENETRE][0]["timestamp"] = (
        reference - timedelta(seconds=51)
    ).isoformat()
    resultats = activitywatch.collecter_evenements(DEVICE_ID, maintenant=reference)
    assert len(resultats) == 1
    assert resultats[0]["event_type"] == "window_activity"


def test_inference_du_statut_d_activite() -> None:
    debut = datetime(2026, 12, 22, 10, 0, tzinfo=UTC)
    fenetre = {
        "timestamp": debut.isoformat(),
        "duration": 60.0,
        "data": {"app": "Docker Desktop.exe", "title": "travail"},
    }
    actif = {
        "timestamp": (debut - timedelta(seconds=10)).isoformat(),
        "duration": 120.0,
        "data": {"status": "not-afk"},
    }
    inactif = {
        "timestamp": (debut - timedelta(seconds=10)).isoformat(),
        "duration": 120.0,
        "data": {"status": "afk"},
    }
    assert activitywatch.infer_activity_status(fenetre, [actif]) == "active"
    assert activitywatch.infer_activity_status(fenetre, [inactif]) == "inactive"
    # Même recouvrement des deux statuts : aucun ne l'emporte.
    assert activitywatch.infer_activity_status(fenetre, [actif, inactif]) == "unknown"
    assert activitywatch.infer_activity_status(fenetre, []) == "unknown"


def test_activitywatch_indisponible_est_trace_sans_effacer_la_collecte(session, faux_aw) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = connexion_employe()
    faux_aw["events"] = evenements_faux()
    assert client.post("/api/v1/collecte/collecteur/demarrer", headers=entetes).status_code == 200
    attendus = ids_attendus(faux_aw)

    faux_aw["disponible"] = False
    reponse = client.post("/api/v1/collecte/collecteur/synchroniser", headers=entetes)

    assert reponse.status_code == 503
    assert "ActivityWatch" in reponse.json()["detail"]

    etat = client.get("/api/v1/collecte/collecteur", headers=entetes)
    assert etat.status_code == 200
    corps = etat.json()
    assert corps["active"] is True
    assert corps["available"] is False
    assert corps["last_sync_at"] is not None
    assert "ActivityWatch indisponible" in corps["last_error"]

    session.expire_all()
    conserves = session.scalars(
        select(CollectionEvent).where(CollectionEvent.event_id.in_(attendus))
    ).all()
    assert len(conserves) == 3


# --- Arrêt sur retrait du consentement ou purge ------------------------------


def test_retrait_du_consentement_arrete_le_collecteur(session, faux_aw) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = connexion_employe()
    faux_aw["events"] = evenements_faux()
    assert client.post("/api/v1/collecte/collecteur/demarrer", headers=entetes).status_code == 200

    retrait = client.put(
        "/api/v1/profil/consentements",
        json={"collect": False, "reason": "Retrait du consentement de collecte"},
        headers=entetes,
    )
    assert retrait.status_code == 200, retrait.text

    session.expire_all()
    etat = session.scalar(select(CollectorState).where(CollectorState.employee_id == EMPLOYEE_ID))
    assert etat is not None
    assert etat.active is False
    assert etat.stopped_at is not None

    synchronisation = client.post("/api/v1/collecte/collecteur/synchroniser", headers=entetes)
    assert synchronisation.status_code == 403

    reponse_etat = client.get("/api/v1/collecte/collecteur", headers=entetes)
    assert reponse_etat.json()["active"] is False
    assert reponse_etat.json()["consent"] is False

    retablissement = client.put(
        "/api/v1/profil/consentements",
        json={"collect": True, "reason": "Rétablissement du consentement de collecte"},
        headers=entetes,
    )
    assert retablissement.status_code == 200, retablissement.text
    session.expire_all()
    etat = session.scalar(select(CollectorState).where(CollectorState.employee_id == EMPLOYEE_ID))
    assert etat is not None
    assert etat.active is False
    assert etat.last_error is None

    redemarrage = client.post("/api/v1/collecte/collecteur/demarrer", headers=entetes)
    assert redemarrage.status_code == 200, redemarrage.text
    assert redemarrage.json()["active"] is True


def test_purge_des_donnees_arrete_le_collecteur(session, faux_aw) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = connexion_employe()
    faux_aw["events"] = evenements_faux()
    assert client.post("/api/v1/collecte/collecteur/demarrer", headers=entetes).status_code == 200
    attendus = ids_attendus(faux_aw)

    purge = client.delete("/api/v1/profil/collecte", headers=entetes)
    assert purge.status_code == 200, purge.text

    session.expire_all()
    etat = session.scalar(select(CollectorState).where(CollectorState.employee_id == EMPLOYEE_ID))
    assert etat is not None
    assert etat.active is False
    assert etat.stopped_at is not None
    assert etat.last_error == "Données de collecte purgées."

    restants = session.scalars(
        select(CollectionEvent).where(CollectionEvent.event_id.in_(attendus))
    ).all()
    assert restants == []

    synchronisation = client.post("/api/v1/collecte/collecteur/synchroniser", headers=entetes)
    assert synchronisation.status_code == 409


# --- Boucle du worker --------------------------------------------------------


def test_le_worker_synchronise_les_collecteurs_actifs_avec_minuterie(session, faux_aw) -> None:
    seed(session, MOT_DE_PASSE)
    entetes = connexion_employe()
    assert client.post("/api/v1/collecte/collecteur/demarrer", headers=entetes).status_code == 200

    # Aucun événement au démarrage : le collecteur est actif, sans relevé.
    assert activitywatch.synchroniser_collecteurs_actifs(session) == 1
    faux_aw["events"] = evenements_faux()
    attendus = ids_attendus(faux_aw)

    # Deuxième passage immédiat : la minuterie diffère la lecture.
    assert activitywatch.synchroniser_collecteurs_actifs(session) == 1
    session.expire_all()
    assert (
        session.scalars(select(CollectionEvent).where(CollectionEvent.event_id.in_(attendus))).all()
        == []
    )

    etat = session.scalar(select(CollectorState).where(CollectorState.employee_id == EMPLOYEE_ID))
    assert etat is not None
    etat.last_attempt_at = datetime.now(UTC) - timedelta(seconds=60)
    session.commit()

    assert activitywatch.synchroniser_collecteurs_actifs(session) == 1
    session.expire_all()
    evenements = session.scalars(
        select(CollectionEvent).where(CollectionEvent.event_id.in_(attendus))
    ).all()
    assert len(evenements) == 3
    execution = session.scalar(
        select(CollectionRun)
        .where(CollectionRun.employee_id == EMPLOYEE_ID, CollectionRun.events_count == 3)
        .order_by(CollectionRun.started_at.desc())
    )
    assert execution is not None
