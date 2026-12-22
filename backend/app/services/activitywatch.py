"""Collecteur ActivityWatch côté serveur.

L'API locale d'ActivityWatch (`http://localhost:5600/api/0`) n'autorise pas
les appels depuis un navigateur : elle n'émet aucun en-tête CORS. Le
navigateur ne peut donc pas lire les observations directement. Le serveur
s'en charge : il interroge l'API locale du poste, normalise les relevés au
format d'ingestion v3 déjà accepté par ``ingest_batch``, puis les confie à
ce même service.

Le serveur reste l'autorité :

- le consentement de collecte est vérifié à chaque synchronisation ;
- la déduplication et la traçabilité sont celles de `ingest_batch` ;
- l'état du collecteur ne contient aucun jeton de synchronisation ni relevé
  brut, seulement l'état et les horodatages de synchronisation.

Le collecteur ne tourne que lorsqu'un collaborateur l'a démarré depuis son
espace : la boucle du worker synchronise les seuls collecteurs actifs.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import logging
import urllib.error
import urllib.parse
import urllib.request
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.tenant import contexte_organization, portee_plateforme
from app.models import CollectionEvent, CollectorState, Device
from app.schemas.collection import IngestionBatch
from app.services import collection as service_collection

journal = logging.getLogger("workadapt.collecteur")

#: Fenêtre de relecture des événements de fenêtre (secondes).
FENETRE_FENETRE_S = 3600

#: Fenêtre de relecture des événements d'inactivité (secondes).
FENETRE_INACTIVITE_S = 86400

#: Types de buckets ActivityWatch retenus.
TYPES_BUCKETS = ("currentwindow", "afkstatus")

#: Libellé du poste local créé pour la collecte ActivityWatch.
LIBELLE_POSTE_LOCAL = "Poste local (ActivityWatch)"


class ActivityWatchIndisponible(Exception):
    """L'API locale ActivityWatch ne répond pas ou renvoie une réponse invalide."""


class ConsentementRequis(Exception):
    """Le collaborateur n'a pas consenti à la collecte."""


class CollecteurInactif(Exception):
    """Le collecteur n'est pas démarré pour ce collaborateur."""


@dataclass
class EtatCollecteur:
    """État du collecteur ActivityWatch d'un collaborateur."""

    active: bool
    available: bool
    consent: bool
    started_at: datetime | None = None
    stopped_at: datetime | None = None
    last_attempt_at: datetime | None = None
    last_sync_at: datetime | None = None
    last_error: str | None = None
    device_id: str | None = None


@dataclass
class RapportSynchronisation:
    """Résultat d'une synchronisation du collecteur."""

    etat: EtatCollecteur
    received: int = 0
    accepted: int = 0
    duplicates: int = 0
    rejected: int = 0
    run_id: uuid.UUID | None = None
    message: str = ""


# ---------------------------------------------------------------------------
# Lecture de l'API locale ActivityWatch
# ---------------------------------------------------------------------------


def _demander_json(chemin: str, params: dict[str, str] | None = None) -> Any:
    """Lit une ressource JSON de l'API ActivityWatch locale."""
    base = settings.activitywatch_api_url.rstrip("/")
    url = f"{base}/{chemin.lstrip('/')}"
    if params:
        url = f"{url}?{urllib.parse.urlencode(params)}"
    requete = urllib.request.Request(url, headers={"Accept": "application/json"})
    try:
        with urllib.request.urlopen(
            requete, timeout=settings.collector_http_timeout_s
        ) as reponse:
            brut = reponse.read().decode("utf-8")
    except (urllib.error.URLError, TimeoutError, OSError) as erreur:
        raise ActivityWatchIndisponible(str(erreur)[:200]) from erreur
    try:
        return json.loads(brut)
    except json.JSONDecodeError as erreur:
        raise ActivityWatchIndisponible("Réponse ActivityWatch illisible.") from erreur


def lire_buckets() -> dict[str, dict[str, Any]]:
    """Buckets exposés par l'API locale ActivityWatch."""
    buckets = _demander_json("buckets/")
    if not isinstance(buckets, dict):
        raise ActivityWatchIndisponible("Réponse ActivityWatch inattendue (buckets).")
    return buckets


def lire_evenements(
    bucket_id: str, debut: datetime, fin: datetime
) -> list[dict[str, Any]]:
    """Événements d'un bucket ActivityWatch entre deux instants."""
    encode = urllib.parse.quote(bucket_id, safe="")
    evenements = _demander_json(
        f"buckets/{encode}/events",
        {"start": debut.isoformat(), "end": fin.isoformat()},
    )
    if not isinstance(evenements, list):
        raise ActivityWatchIndisponible("Réponse ActivityWatch inattendue (événements).")
    return evenements


def verifier_disponibilite() -> bool:
    """Vrai si l'API locale ActivityWatch répond."""
    try:
        lire_buckets()
    except ActivityWatchIndisponible:
        return False
    return True


# ---------------------------------------------------------------------------
# Normalisation des relevés ActivityWatch
# ---------------------------------------------------------------------------


def parse_timestamp(valeur: Any) -> datetime:
    """Horodatage ISO 8601 en datetime UTC."""
    if not valeur:
        raise ValueError("Horodatage manquant")
    analyse = datetime.fromisoformat(str(valeur).replace("Z", "+00:00"))
    if analyse.tzinfo is None:
        analyse = analyse.replace(tzinfo=UTC)
    return analyse.astimezone(UTC)


def classer_application(app_name: str | None) -> str:
    """Classe une application selon son nom de processus."""
    app = (app_name or "").lower()
    if any(nom in app for nom in ("chrome", "firefox", "msedge", "brave", "opera")):
        return "browser"
    if any(
        nom in app
        for nom in ("code.exe", "antigravity", "pycharm", "idea64", "eclipse", "webstorm", "devenv")
    ):
        return "development"
    if any(
        nom in app for nom in ("winword", "excel", "powerpnt", "outlook", "notepad", "notepad++")
    ):
        return "office"
    if any(nom in app for nom in ("teams", "slack", "discord", "zoom")):
        return "communication"
    if any(nom in app for nom in ("explorer.exe", "filemanager")):
        return "file_management"
    return "other"


def nom_outil(app_name: str | None) -> str:
    """Nom lisible de l'outil observé, sans suffixe exécutable."""
    nom = str(app_name or "").strip()
    if nom.lower().endswith(".exe"):
        nom = nom[:-4]
    return nom or "Poste de travail"


def create_event_key(bucket_id: str, event: dict[str, Any]) -> str:
    """Clé de déduplication d'un événement ActivityWatch.

    La durée est volontairement exclue : elle peut évoluer pendant la mise
    à jour d'un événement par ActivityWatch.
    """
    identite = {
        "bucket_id": bucket_id,
        "timestamp": event.get("timestamp"),
        "data": event.get("data", {}),
    }
    contenu = json.dumps(
        identite, sort_keys=True, ensure_ascii=False, separators=(",", ":")
    )
    return hashlib.sha256(contenu.encode("utf-8")).hexdigest()


def normaliser_evenement(
    bucket_id: str,
    bucket: dict[str, Any],
    event: dict[str, Any],
    device_id: str,
    activity_status_override: str | None = None,
) -> dict[str, Any] | None:
    """Adapte un événement ActivityWatch au contrat d'ingestion v3."""
    data = event.get("data", {})
    if not isinstance(data, dict):
        data = {}

    bucket_type = str(bucket.get("type", "unknown"))
    timestamp = event.get("timestamp")
    try:
        event_start = parse_timestamp(timestamp)
        duration = float(event.get("duration", 0) or 0)
    except (ValueError, TypeError):
        return None
    if duration < 0:
        return None
    event_end = event_start + timedelta(seconds=duration)

    app_document: dict[str, Any] | None = None
    if bucket_type == "currentwindow":
        event_type = "window_activity"
        app_name = str(data.get("app", "unknown"))
        titre = str(data.get("title", "") or "")
        categorie = classer_application(app_name)
        outil = nom_outil(app_name)
        activity_status = activity_status_override or "unknown"
        safe_data = {
            "app": app_name,
            "title": titre,
            "application_category": categorie,
        }
        app_document = {
            "name": app_name,
            "tool": outil,
            "category": categorie,
            "title": titre,
        }
    elif bucket_type == "afkstatus":
        event_type = "idle_status"
        raw_status = str(data.get("status", "unknown"))
        if raw_status == "not-afk":
            activity_status = "active"
        elif raw_status == "afk":
            activity_status = "inactive"
        else:
            activity_status = "unknown"
        safe_data = {"status": raw_status}
    else:
        event_type = "other"
        activity_status = "unknown"
        safe_data = {}

    return {
        "event_id": create_event_key(bucket_id, event),
        "source": "workadapt_agent",
        "schema_version": 3,
        "device_id": device_id,
        "bucket_id": bucket_id,
        "bucket_type": bucket_type,
        "event_type": event_type,
        "event_start": event_start.isoformat(),
        "event_end": event_end.isoformat(),
        "timestamp": event_start.isoformat(),
        "duration_seconds": round(duration, 3),
        "activity_status": activity_status,
        "app": app_document,
        "data": safe_data,
        "collected_at": datetime.now(UTC).isoformat(),
    }


def infer_activity_status(
    window_event: dict[str, Any], afk_events: list[dict[str, Any]]
) -> str:
    """Statut d'activité d'une fenêtre, déduit des chevauchements AFK."""
    try:
        window_start = parse_timestamp(window_event.get("timestamp"))
        window_duration = float(window_event.get("duration", 0) or 0)
    except (ValueError, TypeError):
        return "unknown"
    if window_duration <= 0:
        return "unknown"
    window_end = window_start + timedelta(seconds=window_duration)

    chevauchement = {"active": 0.0, "inactive": 0.0}
    for afk_event in afk_events:
        data = afk_event.get("data", {})
        if not isinstance(data, dict):
            continue
        raw_status = data.get("status")
        if raw_status == "not-afk":
            statut = "active"
        elif raw_status == "afk":
            statut = "inactive"
        else:
            continue
        try:
            afk_start = parse_timestamp(afk_event.get("timestamp"))
            afk_duration = float(afk_event.get("duration", 0) or 0)
        except (ValueError, TypeError):
            continue
        if afk_duration <= 0:
            continue
        afk_end = afk_start + timedelta(seconds=afk_duration)
        debut = max(window_start, afk_start)
        fin = min(window_end, afk_end)
        secondes = (fin - debut).total_seconds()
        if secondes > 0:
            chevauchement[statut] += secondes

    actif = chevauchement["active"]
    inactif = chevauchement["inactive"]
    if actif == 0 and inactif == 0:
        return "unknown"
    if actif > inactif:
        return "active"
    if inactif > actif:
        return "inactive"
    return "unknown"


def collecter_evenements(
    device_id: str, *, maintenant: datetime | None = None
) -> list[dict[str, Any]]:
    """Relève les événements ActivityWatch finalisés et les normalise en v3."""
    now = maintenant or datetime.now(UTC)
    buckets = lire_buckets()
    selection = {
        bucket_id: bucket
        for bucket_id, bucket in buckets.items()
        if isinstance(bucket, dict) and bucket.get("type") in TYPES_BUCKETS
    }

    evenements_par_bucket: dict[str, list[dict[str, Any]]] = {}
    for bucket_id, bucket in selection.items():
        fenetre = FENETRE_INACTIVITE_S if bucket.get("type") == "afkstatus" else FENETRE_FENETRE_S
        debut = now - timedelta(seconds=fenetre)
        evenements_par_bucket[bucket_id] = lire_evenements(bucket_id, debut, now)

    afk_events: list[dict[str, Any]] = []
    for bucket_id, bucket in selection.items():
        if bucket.get("type") == "afkstatus":
            afk_events.extend(evenements_par_bucket[bucket_id])

    retard = timedelta(seconds=settings.collector_finalization_delay_s)
    limites = now - retard
    resultats: list[dict[str, Any]] = []
    for bucket_id, bucket in selection.items():
        for event in evenements_par_bucket[bucket_id]:
            if not isinstance(event, dict):
                continue
            if event.get("timestamp") is None or event.get("duration") is None:
                continue
            try:
                debut = parse_timestamp(event.get("timestamp"))
                duree = float(event.get("duration"))
            except (ValueError, TypeError):
                continue
            if duree < 0:
                continue
            if debut + timedelta(seconds=duree) > limites:
                # L'événement n'est pas encore stabilisé : il sera relu au
                # prochain passage, une fois activitywatch terminé.
                continue
            statut_override = None
            if bucket.get("type") == "currentwindow":
                statut_override = infer_activity_status(event, afk_events)
            normalise = normaliser_evenement(
                bucket_id,
                bucket,
                event,
                device_id,
                activity_status_override=statut_override,
            )
            if normalise is not None:
                resultats.append(normalise)
    return resultats


# ---------------------------------------------------------------------------
# État et pilotage du collecteur
# ---------------------------------------------------------------------------


def _etat_ligne(session: Session, employee_id: str) -> CollectorState | None:
    return session.scalar(
        select(CollectorState).where(CollectorState.employee_id == employee_id)
    )


def _etat_ligne_verrouille(session: Session, employee_id: str) -> CollectorState | None:
    return session.scalar(
        select(CollectorState)
        .where(CollectorState.employee_id == employee_id)
        .with_for_update()
    )


def assurer_appareil_local(session: Session, employee_id: str) -> Device:
    """Poste local déterministe portant les relevés ActivityWatch.

    Aucun jeton de synchronisation n'est délivré : c'est le serveur qui
    transmet les relevés, jamais le navigateur.
    """
    device_id = f"activitywatch-{employee_id}"[:128]
    appareil = session.scalar(select(Device).where(Device.device_id == device_id))
    if appareil is None:
        appareil = Device(
            employee_id=employee_id,
            device_id=device_id,
            label=LIBELLE_POSTE_LOCAL,
            platform="activitywatch",
        )
        session.add(appareil)
        session.flush()
    return appareil


def etat_collecteur(
    session: Session, employee_id: str, *, verifier_api: bool = True
) -> EtatCollecteur:
    """État courant du collecteur ActivityWatch d'un collaborateur."""
    ligne = _etat_ligne(session, employee_id)
    consentement = service_collection.consent_collecte(session, employee_id)
    disponible = verifier_disponibilite() if verifier_api else False
    if ligne is None:
        return EtatCollecteur(
            active=False,
            available=disponible,
            consent=consentement,
            device_id=f"activitywatch-{employee_id}"[:128],
        )
    return EtatCollecteur(
        active=bool(ligne.active),
        available=disponible,
        consent=consentement,
        started_at=ligne.started_at,
        stopped_at=ligne.stopped_at,
        last_attempt_at=ligne.last_attempt_at,
        last_sync_at=ligne.last_sync_at,
        last_error=ligne.last_error,
        device_id=ligne.device_id,
    )


def desactiver_collecteur(
    session: Session, employee_id: str, raison: str | None = None
) -> bool:
    """Arrête le collecteur s'il était actif, sans valider la transaction."""
    ligne = _etat_ligne(session, employee_id)
    if ligne is None:
        return False
    if not ligne.active:
        return False
    ligne.active = False
    ligne.stopped_at = datetime.now(UTC)
    if raison:
        ligne.last_error = raison
    return True


def oublier_erreur_consentement(session: Session, employee_id: str) -> None:
    """Efface la trace d'arrêt liée au retrait quand le consentement est rétabli."""
    ligne = _etat_ligne(session, employee_id)
    if ligne is not None and ligne.last_error == "Consentement de collecte retiré.":
        ligne.last_error = None


def demarrer_collecte(session: Session, employee_id: str) -> EtatCollecteur:
    """Démarre la collecte ActivityWatch pour le collaborateur connecté."""
    if not service_collection.consent_collecte(session, employee_id):
        raise ConsentementRequis()

    now = datetime.now(UTC)
    appareil = assurer_appareil_local(session, employee_id)
    ligne = _etat_ligne_verrouille(session, employee_id)
    if ligne is None:
        ligne = CollectorState(
            employee_id=employee_id,
            active=True,
            device_id=appareil.device_id,
            started_at=now,
        )
        session.add(ligne)
    else:
        etait_active = bool(ligne.active)
        ligne.active = True
        ligne.device_id = appareil.device_id
        if not etait_active or ligne.started_at is None:
            ligne.started_at = now
        ligne.stopped_at = None
        ligne.last_error = None
    session.commit()

    # Première synchronisation immédiate : l'utilisateur voit ses relevés
    # sans attendre le tour suivant du worker. Une indisponibilité
    # d'ActivityWatch est tracée sans empêcher le démarrage.
    with contextlib.suppress(ActivityWatchIndisponible, CollecteurInactif, ConsentementRequis):
        synchroniser_collecte(session, employee_id, force=True)
    return etat_collecteur(session, employee_id)


def arreter_collecte(session: Session, employee_id: str) -> EtatCollecteur:
    """Arrête la collecte ActivityWatch pour le collaborateur connecté."""
    ligne = _etat_ligne_verrouille(session, employee_id)
    if ligne is not None and ligne.active:
        ligne.active = False
        ligne.stopped_at = datetime.now(UTC)
        session.commit()
    return etat_collecteur(session, employee_id)


def _rapport_depuis_ligne(
    session: Session,
    employee_id: str,
    ligne: CollectorState,
    *,
    disponible: bool,
    recus: int = 0,
    acceptes: int = 0,
    doublons: int = 0,
    rejetes: int = 0,
    run_id: uuid.UUID | None = None,
    message: str = "",
) -> RapportSynchronisation:
    consentement = service_collection.consent_collecte(session, employee_id)
    etat = EtatCollecteur(
        active=bool(ligne.active),
        available=disponible,
        consent=consentement,
        started_at=ligne.started_at,
        stopped_at=ligne.stopped_at,
        last_attempt_at=ligne.last_attempt_at,
        last_sync_at=ligne.last_sync_at,
        last_error=ligne.last_error,
        device_id=ligne.device_id,
    )
    return RapportSynchronisation(
        etat=etat,
        received=recus,
        accepted=acceptes,
        duplicates=doublons,
        rejected=rejetes,
        run_id=run_id,
        message=message,
    )


def synchroniser_collecte(
    session: Session, employee_id: str, *, force: bool = False
) -> RapportSynchronisation:
    """Relève ActivityWatch et ingère les nouveaux événements du collaborateur.

    La synchronisation est réservée à un collecteur actif et consentant. Le
    verrou sur la ligne d'état sérialise deux synchronisations simultanées
    (worker et clic utilisateur). Le rapprochement des `event_id` déjà
    connus évite de créer une exécution de collecte vide.
    """
    now = datetime.now(UTC)
    ligne = _etat_ligne_verrouille(session, employee_id)

    if not service_collection.consent_collecte(session, employee_id):
        if ligne is not None and ligne.active:
            ligne.active = False
            ligne.stopped_at = now
            ligne.last_error = "Consentement de collecte retiré."
            session.commit()
        else:
            session.rollback()
        raise ConsentementRequis()

    if ligne is None or not ligne.active:
        session.rollback()
        raise CollecteurInactif()

    if not force and ligne.last_attempt_at is not None:
        ecoule = (now - ligne.last_attempt_at).total_seconds()
        if 0 <= ecoule < settings.collector_sync_interval_s:
            rapport = _rapport_depuis_ligne(
                session,
                employee_id,
                ligne,
                disponible=True,
                message="Synchronisation récente : relevé différé.",
            )
            # Libère le verrou de ligne sans modifier l'état.
            session.commit()
            return rapport

    appareil = assurer_appareil_local(session, employee_id)
    ligne.device_id = appareil.device_id
    ligne.last_attempt_at = now

    try:
        releves = collecter_evenements(appareil.device_id, maintenant=now)
    except ActivityWatchIndisponible as erreur:
        ligne.last_error = f"ActivityWatch indisponible : {str(erreur)[:160]}"
        session.commit()
        raise
    except Exception as erreur:  # pragma: no cover - garde-fou de robustesse
        ligne.last_error = f"Lecture ActivityWatch impossible : {type(erreur).__name__}"
        session.commit()
        raise ActivityWatchIndisponible(type(erreur).__name__) from erreur

    candidats: dict[str, dict[str, Any]] = {}
    for releve in releves:
        event_id = str(releve.get("event_id", ""))
        if event_id:
            candidats.setdefault(event_id, releve)

    connus: set[str] = set()
    if candidats:
        connus = set(
            session.scalars(
                select(CollectionEvent.event_id).where(
                    CollectionEvent.employee_id == employee_id,
                    CollectionEvent.event_id.in_(list(candidats)),
                )
            ).all()
        )
    nouveaux = [releve for event_id, releve in candidats.items() if event_id not in connus]
    doublons = len(candidats) - len(nouveaux)
    recus = len(candidats)

    if not nouveaux:
        ligne.last_sync_at = now
        ligne.last_error = None
        session.commit()
        return _rapport_depuis_ligne(
            session,
            employee_id,
            ligne,
            disponible=True,
            recus=recus,
            doublons=doublons,
            message="Aucun nouvel événement à ingérer.",
        )

    lot = IngestionBatch(schema_version=3, events=nouveaux)
    try:
        rapport = service_collection.ingest_batch(session, appareil, lot)
    except service_collection.CollectionNotAllowed as erreur:
        ligne = _etat_ligne_verrouille(session, employee_id) or ligne
        ligne.active = False
        ligne.stopped_at = now
        ligne.last_error = "Consentement de collecte retiré."
        session.commit()
        raise ConsentementRequis() from erreur

    ligne = _etat_ligne_verrouille(session, employee_id) or ligne
    ligne.last_sync_at = now
    ligne.last_error = None
    session.commit()
    doublons_total = doublons + rapport.duplicates
    message = f"{rapport.accepted} événement(s) ingéré(s)"
    if doublons_total:
        message += f", {doublons_total} doublon(s)"
    message += "."
    return _rapport_depuis_ligne(
        session,
        employee_id,
        ligne,
        disponible=True,
        recus=recus,
        acceptes=rapport.accepted,
        doublons=doublons_total,
        rejetes=rapport.rejected,
        run_id=rapport.run_id,
        message=message,
    )


def synchroniser_collecteurs_actifs(session: Session) -> int:
    """Synchronise les collecteurs actifs de toutes les organisations.

    Réservé à la boucle du worker : la sélection traverse les organisations
    sous `portee_plateforme`, puis chaque synchronisation revient dans le
    périmètre de l'organisation du collecteur. Une erreur sur un collecteur
    n'interrompt pas les autres.
    """
    with portee_plateforme():
        actifs = list(
            session.execute(
                select(CollectorState.organization_id, CollectorState.employee_id).where(
                    CollectorState.active.is_(True)
                )
            ).all()
        )
    session.commit()

    synchronises = 0
    for organisation_id, employee_id in actifs:
        with contexte_organization(organisation_id):
            try:
                rapport = synchroniser_collecte(session, employee_id, force=False)
                if rapport.accepted:
                    journal.info(
                        "collecteur %s : %d événement(s) ingéré(s)",
                        employee_id,
                        rapport.accepted,
                    )
                synchronises += 1
            except CollecteurInactif:
                session.rollback()
            except ConsentementRequis:
                session.rollback()
            except ActivityWatchIndisponible as erreur:
                session.rollback()
                journal.info("collecteur %s : ActivityWatch indisponible (%s)", employee_id, erreur)
            except Exception:  # pragma: no cover - un collecteur ne casse pas la boucle
                session.rollback()
                journal.exception("collecteur %s : synchronisation impossible", employee_id)
    return synchronises
