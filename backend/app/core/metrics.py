"""Mesure de la latence API.

Le KPI « Temps de réponse API » doit être **observé**, jamais recopié d'une
valeur de démonstration. Chaque requête-response est chronométrée et conservée
dans une fenêtre glissante : la moyenne observée alimente le tableau de bord
RH.

La mesure est volontairement en mémoire : elle décrit le comportement du
processus qui répond, pas un état métier à conserver en base.
"""

import time
from collections import deque
from collections.abc import Awaitable, Callable
from threading import Lock

from fastapi import Request, Response

# Fenêtre d'observation : les N dernières requêtes.
FENETRE = 200

_latences: deque[float] = deque(maxlen=FENETRE)
_requetes = 0
_verrou = Lock()


def enregistrer(duree: float) -> None:
    """Conserve la durée d'une requête, exprimée en secondes."""
    global _requetes
    with _verrou:
        _latences.append(duree)
        _requetes += 1


def latence_moyenne() -> float:
    """Latence moyenne observée, en secondes."""
    with _verrou:
        if not _latences:
            return 0.0
        return sum(_latences) / len(_latences)


def nombre_requetes() -> int:
    """Nombre de requêtes observées depuis le démarrage du processus."""
    with _verrou:
        return _requetes


def reinitialiser() -> None:
    """Vide l'observation : réservé aux tests."""
    global _requetes
    with _verrou:
        _latences.clear()
        _requetes = 0


async def middleware_latence(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    """Chronomètre chaque appel et expose la durée dans un en-tête."""
    depart = time.perf_counter()
    reponse = await call_next(request)
    duree = time.perf_counter() - depart
    enregistrer(duree)
    reponse.headers["X-Temps-Reponse"] = f"{duree:.3f}"
    return reponse
