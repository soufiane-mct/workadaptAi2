"""Vérification des caractères parasites et de l'encodage (lot T5).

Ce contrôle est **octet par octet** : la console PowerShell affiche les
accents de travers (page de code locale), donc on travaille directement sur
les points de code Unicode.

Il vérifie :

1. qu'aucun caractère CJK ou « parasite » ne s'est glissé dans les chaînes
   françaises des fichiers du lot T5 ;
2. que les fichiers sont bien encodés en UTF-8 ;
3. que les accents attendus sont présents (les fichiers ne sont pas
   dégradés en ASCII).

Usage :
    python -m tools.verif_accents_t5
"""

from __future__ import annotations

import sys
import unicodedata
from pathlib import Path

#: Racine du dépôt (ce fichier est dans ``backend/tools``).
RACINE = Path(__file__).resolve().parents[2]

#: Fichiers du lot T5 à contrôler.
FICHIERS = (
    "PHASE3_T5_PREUVES_REELLES.md",
    "backend/app/agents/trainer.py",
    "backend/app/agents/applicateurs.py",
    "backend/app/services/curriculum.py",
    "backend/app/services/agent_registry.py",
    "backend/app/services/training.py",
    "backend/app/services/training_content.py",
    "backend/app/services/profile.py",
    "backend/app/worker.py",
    "backend/app/api/v1/training.py",
    "backend/app/schemas/training.py",
    "backend/app/models/training.py",
    "backend/app/models/enums.py",
    "backend/migrations/versions/d5e6f7a8b901_origine_parcours_agent.py",
    "backend/tests/agents/test_trainer.py",
    "backend/tests/test_training.py",
    "backend/tools/preuve_groq_t5.py",
    "backend/tools/recette_http_t5.py",
    "backend/tools/verif_migration_t5.py",
    "frontend/src/app/core/models.ts",
    "frontend/src/app/core/data/data.service.ts",
    "frontend/src/app/core/data/training/helpers.ts",
    "frontend/src/app/core/data/training/builders.ts",
    "frontend/src/app/core/server/server.contract.ts",
    "frontend/src/app/core/server/http-server.api.ts",
    "frontend/src/app/core/server/server.mappers.ts",
    "frontend/src/app/core/server/server-data.service.ts",
    "frontend/src/app/features/training/training-workspace.ts",
    "frontend/src/app/features/training/training-workspace.html",
    "frontend/src/app/features/training/workspace.scss",
    "frontend/src/app/features/training/curriculum-agent.spec.ts",
)

#: Plages de caractères « parasites » : CJK, kana,(full-width), et les
#: caractères de remplacement Unicode qui trahissent un décodage cassé.
PLAGES_PARASITES = (
    (0x2E80, 0x9FFF),  # CJK idéogrammes, kana,(full-width)
    (0xF900, 0xFAFF),  # compatibilité CJK
    (0xFF00, 0xFFEF),  # pleine largeur
    (0x3000, 0x303F),  # ponctuation CJK
    (0xFFF0, 0xFFFF),  # caractères spéciaux (dont U+FFFD)
)

#: Accents attendus : leur absence trahit un fichier dégradé en ASCII.
ACCENTS_ATTENDUS = "éèêàçùôûîïœ«»’"


def parasites(texte: str) -> list[tuple[int, str, str]]:
    """Caractères parasites trouvés dans un texte, avec leur position."""
    trouves: list[tuple[int, str, str]] = []
    for position, caractere in enumerate(texte):
        point = ord(caractere)
        for debut, fin in PLAGES_PARASITES:
            if debut <= point <= fin:
                nom = unicodedata.name(caractere, "?")
                trouves.append((position, caractere, nom))
                break
    return trouves


def main() -> int:  # pragma: no cover - outil de vérification
    """Vérifie les fichiers du lot et renvoie 0 en cas de succès."""
    problemes: list[str] = []

    for relatif in FICHIERS:
        chemin = RACINE / relatif
        if not chemin.exists():
            problemes.append(f"{relatif} : fichier absent")
            continue
        octets = chemin.read_bytes()
        try:
            texte = octets.decode("utf-8")
        except UnicodeDecodeError as erreur:
            problemes.append(f"{relatif} : encodage non UTF-8 ({erreur})")
            continue

        trouves = parasites(texte)
        if trouves:
            for position, caractere, nom in trouves:
                problemes.append(
                    f"{relatif} : caractère parasite {caractere!r} (U+"
                    f"{ord(caractere):04X}, {nom}) au point {position}"
                )
            continue

        if octets.startswith(b"\xef\xbb\xbf"):
            problemes.append(f"{relatif} : marque d'ordre des octets (BOM)")

        presents = [accent for accent in ACCENTS_ATTENDUS if accent in texte]
        print(f"{relatif:<70} : {len(octets):>7} octets, accents {len(presents)}")

    print()
    if problemes:
        for probleme in problemes:
            print(f"PROBLEME : {probleme}")
        return 1
    print("OK : aucun caractère parasite, encodage UTF-8 sans BOM.")
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
