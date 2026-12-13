"""Exécute une preuve en capturant le journal applicatif dans un fichier.

Le journal du produit (`logging`) est capturé **séparément** de la sortie
console de la preuve. La distinction est importante : la sortie d'un outil
de preuve est son *rapport*, et elle nomme le collaborateur synthétique que
l'outil manipule ; le journal du service, lui, ne doit nommer personne.

Sans cette séparation, le contrôle d'hygiène des journaux serait trompeur :
il ne verrait que le rapport de l'outil, pas ce que le service écrit
réellement.

Usage :

    python -m tools.execution_avec_journal_t10 <module> <fichier-journal>

Le code de retour est celui de la preuve.
"""

from __future__ import annotations

import importlib
import logging
import sys
from pathlib import Path


def _installer_handler(chemin: Path) -> logging.Handler:
    """Branche un handler de fichier sur la racine des journaux."""
    chemin.parent.mkdir(parents=True, exist_ok=True)
    handler = logging.FileHandler(chemin, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
    racine = logging.getLogger()
    racine.setLevel(logging.DEBUG)
    racine.addHandler(handler)
    return handler


def main(argv: list[str] | None = None) -> int:
    """Lance la preuve demandée et rend son code de retour."""
    arguments = list(sys.argv[1:] if argv is None else argv)
    if len(arguments) != 2:
        print("Usage : python -m tools.execution_avec_journal_t10 <module> <journal>")
        return 2

    module, journal = arguments
    handler = _installer_handler(Path(journal))
    try:
        cible = importlib.import_module(f"tools.{module}")
        point = getattr(cible, "main", None)
        if point is None:
            print(f"Le module tools.{module} n'expose pas de fonction main().")
            return 2
        return int(point() or 0)
    finally:
        logging.getLogger().removeHandler(handler)
        handler.close()


if __name__ == "__main__":
    raise SystemExit(main())
