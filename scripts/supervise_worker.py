"""Superviseur du worker WorkAdapt.

Le worker est un **processus dédié** : il traite la file des travaux
d'agents. S'il s'arrête, la file reste en attente et l'interface annonce
« en attente » sans jamais l'expliquer. Ce script le surveille et le
relance.

Ce que le superviseur garantit :

- le worker est relancé s'il s'arrête par accident (code de sortie non nul,
  exception, arrêt du système) ;
- les relances sont **espacées** (backoff exponentiel borné) : une panne
  répétée ne devient pas une boucle de relance qui sature la machine ;
- l'arrêt du superviseur (Ctrl+C, `SIGTERM`) **arrête proprement** le
  worker : aucun job n'est laissé verrouillé par une mort brutale ;
- rien n'est écrit dans les journaux du superviseur qui ne soit déjà
  public : aucune clé, aucun jeton, aucun contenu de charge utile.

Ce script ne remplace pas un superviseur système (systemd, Docker,
Planificateur de tâches Windows). Il fournit un mode de fonctionnement
simple et vérifiable, utilisable en développement comme en pilote encadré.

Usage :

    python scripts/supervise_worker.py
    python scripts/supervise_worker.py --log-file logs/worker.log
    python scripts/supervise_worker.py --python backend/.venv/Scripts/python.exe
"""

from __future__ import annotations

import argparse
import logging
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
BACKEND = RACINE / "backend"

journal = logging.getLogger("workadapt.superviseur")


def _parser() -> argparse.ArgumentParser:
    parseur = argparse.ArgumentParser(
        description="Supervise et relance le worker WorkAdapt.",
    )
    parseur.add_argument(
        "--python",
        default=sys.executable,
        help="Interpréteur Python utilisé pour lancer le worker.",
    )
    parseur.add_argument(
        "--log-file",
        default=str(RACINE / "logs" / "worker-superviseur.log"),
        help="Fichier de journal du superviseur (le worker écrit dans la console).",
    )
    parseur.add_argument(
        "--delai-initial-s",
        type=float,
        default=5.0,
        help="Délai avant la première relance, en secondes.",
    )
    parseur.add_argument(
        "--delai-max-s",
        type=float,
        default=300.0,
        help="Délai maximal entre deux relances, en secondes.",
    )
    parseur.add_argument(
        "--relances-max",
        type=int,
        default=20,
        help="Nombre maximal de relances consécutives avant abandon.",
    )
    parseur.add_argument(
        "--duree-max-s",
        type=float,
        default=0.0,
        help="Durée maximale de surveillance, en secondes (0 = illimitée).",
    )
    return parseur


def _configurer_journal(fichier: str) -> None:
    chemin = Path(fichier)
    chemin.parent.mkdir(parents=True, exist_ok=True)
    journal.setLevel(logging.INFO)
    journal.propagate = False
    for handler in list(journal.handlers):
        journal.removeHandler(handler)
    journal.addHandler(logging.FileHandler(chemin, encoding="utf-8"))
    journal.addHandler(logging.StreamHandler(sys.stdout))


class Superviseur:
    """Relance le worker tant qu'il est censé vivre."""

    def __init__(
        self,
        *,
        python: str,
        delai_initial_s: float,
        delai_max_s: float,
        relances_max: int,
        duree_max_s: float,
    ) -> None:
        self.python = python
        self.delai_initial_s = delai_initial_s
        self.delai_max_s = delai_max_s
        self.relances_max = relances_max
        self.duree_max_s = duree_max_s
        self.processus: subprocess.Popen[bytes] | None = None
        self.arret_demande = False
        self.demarrage = time.monotonic()

    # -- Cycle de vie ----------------------------------------------------

    def demander_arret(self, *_arguments: object) -> None:
        """Signale l'arrêt demandé (Ctrl+C, `SIGTERM`)."""
        self.arret_demande = True
        journal.info("arret demande : le worker va etre arrete proprement")

    def lancer_worker(self) -> subprocess.Popen[bytes]:
        """Démarre le worker dans le dossier `backend/`."""
        commande = [self.python, "-m", "app.worker"]
        journal.info("demarrage du worker : %s", " ".join(commande))
        return subprocess.Popen(  # noqa: S603 - commande construite, arguments maîtrisés
            commande,
            cwd=str(BACKEND),
            env=os.environ.copy(),
        )

    def arreter_worker(self) -> None:
        """Demande l'arrêt du worker, puis attend sa fin."""
        processus = self.processus
        if processus is None or processus.poll() is not None:
            return
        journal.info("envoi de l'arret au worker (pid=%s)", processus.pid)
        try:
            if os.name == "nt":
                processus.terminate()
            else:
                processus.send_signal(signal.SIGTERM)
        except OSError:  # pragma: no cover - le processus est deja mort
            return
        try:
            processus.wait(timeout=30)
        except subprocess.TimeoutExpired:  # pragma: no cover - worker bloque
            journal.warning("le worker ne s'arrete pas : terminaison forcee")
            processus.kill()

    def _attendre(self, processus: subprocess.Popen[bytes]) -> int | None:
        """Attend la fin du worker.

        Renvoie le code de sortie, ou `None` quand la surveillance doit
        s'arrêter (arrêt demandé ou durée maximale atteinte) : dans ce
        cas, le worker est arrêté proprement.
        """
        while True:
            code = processus.poll()
            if code is not None:
                return code
            if self.arret_demande:
                return None
            if self.duree_max_s and time.monotonic() - self.demarrage >= self.duree_max_s:
                journal.info("duree maximale atteinte : arret du worker")
                return None
            time.sleep(0.5)

    # -- Boucle ----------------------------------------------------------

    def executer(self) -> int:
        """Surveille le worker jusqu'à l'arrêt demandé."""
        relances = 0
        self.demarrage = time.monotonic()
        delai = self.delai_initial_s

        while not self.arret_demande:
            self.processus = self.lancer_worker()
            code = self._attendre(self.processus)

            if code is None:
                # Arrêt demandé ou durée maximale : fin de la surveillance.
                self.arreter_worker()
                break

            relances += 1
            journal.warning(
                "worker arrete sans etre sollicite (code=%s) : relance %d/%d dans %.0f s",
                code,
                relances,
                self.relances_max,
                delai,
            )
            if relances > self.relances_max:
                journal.error(
                    "trop de relances consecutives : abandon. Le worker doit etre examine."
                )
                return 2

            # Attente interruptible : Ctrl+C reste honoré pendant la pause.
            fin = time.monotonic() + delai
            while not self.arret_demande and time.monotonic() < fin:
                time.sleep(min(0.5, max(0.0, fin - time.monotonic())))
            delai = min(self.delai_max_s, max(self.delai_initial_s, delai * 2))

        self.arreter_worker()
        return 0


def main(argv: list[str] | None = None) -> int:
    arguments = _parser().parse_args(argv)
    _configurer_journal(arguments.log_file)

    if not BACKEND.is_dir():
        journal.error("dossier backend introuvable : %s", BACKEND)
        return 1
    if not Path(arguments.python).exists() and arguments.python != sys.executable:
        journal.error("interpreteur introuvable : %s", arguments.python)
        return 1

    journal.info("supervision du worker WorkAdapt (dossier %s)", BACKEND)
    superviseur = Superviseur(
        python=arguments.python,
        delai_initial_s=arguments.delai_initial_s,
        delai_max_s=arguments.delai_max_s,
        relances_max=arguments.relances_max,
        duree_max_s=arguments.duree_max_s,
    )

    signal.signal(signal.SIGINT, superviseur.demander_arret)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, superviseur.demander_arret)

    try:
        return superviseur.executer()
    except Exception:  # pragma: no cover - le superviseur ne doit pas die
        journal.exception("erreur dans le superviseur")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
