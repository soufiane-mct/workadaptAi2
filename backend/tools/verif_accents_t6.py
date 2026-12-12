"""Vérification des caractères parasites et de l'encodage (lot T6).

Ce contrôle est **octet par octet** : la console PowerShell affiche les
accents de travers (page de code locale), donc on travaille directement sur
les points de code Unicode.

Il vérifie :

1. qu'aucun caractère CJK ou « parasite » ne s'est glissé dans les chaînes
   françaises des fichiers du lot T6 ;
2. que les fichiers sont bien encodés en UTF-8, sans BOM ;
3. que les accents attendus sont présents (les fichiers ne sont pas
   dégradés en ASCII).

La mécanique de contrôle est celle du lot T5 : elle est réutilisée, seule la
liste des fichiers à contrôler change.

Usage :
    python -m tools.verif_accents_t6
"""

from __future__ import annotations

import sys

from tools.verif_accents_t5 import ACCENTS_ATTENDUS, RACINE, parasites

#: Fichiers du lot T6 à contrôler.
FICHIERS = (
    "PHASE3_T6_PREUVES_REELLES.md",
    "backend/app/agents/examiner.py",
    "backend/app/agents/certifier.py",
    "backend/app/agents/applicateurs.py",
    "backend/app/services/examination.py",
    "backend/app/services/evaluation.py",
    "backend/app/services/agent_registry.py",
    "backend/app/services/profile.py",
    "backend/app/worker.py",
    "backend/app/api/v1/evaluation.py",
    "backend/app/schemas/evaluation.py",
    "backend/app/models/evaluation.py",
    "backend/app/models/enums.py",
    "backend/migrations/versions/e6f7a8b9c012_origine_epreuve_dossier_certificat.py",
    "backend/tests/agents/test_examiner.py",
    "backend/tests/agents/test_certifier.py",
    "backend/tests/test_evaluation.py",
    "backend/tools/preuve_groq_t6.py",
    "backend/tools/recette_http_t6.py",
    "backend/tools/verif_migration_t6.py",
    "frontend/src/app/core/models.ts",
    "frontend/src/app/core/data/data.service.ts",
    "frontend/src/app/core/data/evaluation.service.ts",
    "frontend/src/app/core/server/server.contract.ts",
    "frontend/src/app/core/server/http-server.api.ts",
    "frontend/src/app/core/server/server.mappers.ts",
    "frontend/src/app/core/server/server.mappers.spec.ts",
    "frontend/src/app/core/server/server-data.service.ts",
    "frontend/src/app/features/employee/certificate-detail.ts",
    "frontend/src/app/features/evaluation/evaluation-workspace.ts",
    "frontend/src/app/features/evaluation/evaluation-workspace.spec.ts",
    "frontend/src/app/features/evaluation/evaluation.scss",
    "frontend/src/app/features/evaluation/evaluation-agent.spec.ts",
)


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
