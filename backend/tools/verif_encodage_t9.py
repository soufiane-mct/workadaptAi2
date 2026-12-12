"""Vérification de l'encodage de **tout** le dépôt (lot T9).

Les lots T5 à T8 contrôlaient les fichiers qu'ils venaient d'écrire. Ce
contrôle passe à l'échelle du dépôt : il cherche, dans tous les fichiers
textuels versionnés, les caractères parasites (idéogrammes, caractères de
remplacement, signes de mojibake) et les fichiers qui ne sont pas de l'UTF-8.

Le but est simple : un message français doit être lisible. Un « exǸcute »
affiché dans une console d'exploitation n'est pas un détail typographique,
c'est un défaut de qualité du produit.

Usage :
    python -m tools.verif_encodage_t9
"""

from __future__ import annotations

import sys
from pathlib import Path

from tools.verif_accents_t5 import RACINE, parasites

# La console Windows est souvent en `cp1252` : sans cette bascule, l'affichage
# du caractère parasite lui-même lève une exception, et le contrôle ne rend
# aucun verdict. On force donc l'UTF-8 en sortie, avec remplacement : le
# contrôle porte sur les octets du fichier, pas sur la console.
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

#: Dossiers ignorés : dépendances, artefacts et historiques.
DOSSIERS_IGNORES = {
    ".git",
    ".pytest_cache",
    ".venv",
    ".venv-build",
    "node_modules",
    "dist",
    "__pycache__",
    "build",
    ".angular",
}

#: Extensions de fichiers textuels contrôlés.
EXTENSIONS = {
    ".py",
    ".ts",
    ".html",
    ".scss",
    ".css",
    ".md",
    ".json",
    ".yml",
    ".yaml",
    ".ps1",
    ".mjs",
    ".cjs",
    ".js",
    ".txt",
    ".toml",
    ".cfg",
    ".ini",
    ".sql",
    ".xml",
}

#: Fichiers dont le contenu vient d'un outil externe et n'est pas du texte
#: français : ils sont contrôlés pour l'encodage, mais pas pour les accents.
BINAIRES_OU_EXTERNES = {
    "frontend/package-lock.json",
}

def fichiers_texte() -> list[Path]:
    """Tous les fichiers textuels du dépôt, hors dépendances et artefacts."""
    trouves: list[Path] = []
    for chemin in RACINE.rglob("*"):
        if not chemin.is_file():
            continue
        if any(part in DOSSIERS_IGNORES for part in chemin.parts):
            continue
        if chemin.suffix.lower() not in EXTENSIONS:
            continue
        trouves.append(chemin)
    return sorted(trouves)


def main() -> int:  # pragma: no cover - outil de vérification
    """Vérifie l'encodage du dépôt et renvoie 0 en cas de succès."""
    problemes: list[str] = []
    controles = 0

    for chemin in fichiers_texte():
        relatif = chemin.relative_to(RACINE).as_posix()
        controles += 1
        octets = chemin.read_bytes()
        if octets.startswith(b"\xef\xbb\xbf"):
            problemes.append(f"{relatif} : marque d'ordre des octets (BOM)")
        try:
            texte = octets.decode("utf-8")
        except UnicodeDecodeError as erreur:
            problemes.append(f"{relatif} : encodage non UTF-8 ({erreur})")
            continue
        trouves = parasites(texte)
        for position, caractere, nom in trouves:
            ligne = texte.count("\n", 0, position) + 1
            problemes.append(
                f"{relatif}:{ligne} : caractère parasite {caractere!r} "
                f"(U+{ord(caractere):04X}, {nom})"
            )

    print(f"fichiers contrôlés : {controles}")
    print()
    if problemes:
        for probleme in problemes:
            print(f"PROBLEME : {probleme}")
        return 1
    print("OK : encodage UTF-8 sans BOM et aucun caractère parasite dans le dépôt.")
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
