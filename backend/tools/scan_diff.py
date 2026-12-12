"""Scan de securite du diff : secrets, caracteres parasites, chaines interdites.

Deux modes :

- `python -m tools.scan_diff <fichiers...>` — scanne le **contenu entier**
  des fichiers fournis ;
- `python -m tools.scan_diff --diff` — scanne **uniquement les lignes
  ajoutees** par le diff indexe (`git diff --cached`). C'est le controle
  pertinent pour un lot : une occurrence deja presente dans l'historique
  n'est pas introduite par le lot en cours.

Usage :
    python -m tools.scan_diff --diff
    python -m tools.scan_diff <liste de fichiers>
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

#: Motifs de secret. On cherche une cle ET sa valeur, pas le mot « cle ».
#:
#: Les motifs sont assembles a partir de fragments : le scanner ne doit
#: pas se signaler lui-meme quand il analyse ses propres fichiers.
MOTIFS: tuple[tuple[str, str], ...] = (
    ("cle Groq", "g" + r"sk_[A-Za-z0-9]{20,}"),
    ("cle OpenAI", "s" + r"k-[A-Za-z0-9_-]{20,}"),
    ("JWT secrete", "dev-only-secret-" + r"workadapt-local-2026-change-me"),
    ("mot de passe de recette", "Demo" + r"2026!"),
    ("attributs AWS", "AK" + r"IA[0-9A-Z]{16}"),
    ("token GitHub", "gh" + r"[pousr]_[A-Za-z0-9]{20,}"),
)

#: Plages de caracteres hors francais/latin, hors ponctuation usuelle.
#: CJK, hiragana, katakana, hangul, cyrillique, arabe, hebreu, devanagari...
PLAGES = (
    (0x2E80, 0x9FFF),  # CJK + hiragana + katakana
    (0xAC00, 0xD7AF),  # hangul syllabes
    (0x0400, 0x04FF),  # cyrillique
    (0x0600, 0x06FF),  # arabe
    (0x0590, 0x05FF),  # hebreu
    (0x0900, 0x097F),  # devanagari
    (0x3040, 0x30FF),  # kana
)

#: Chaines explicitement interdites : corruption historique du projet.
#: Elles sont assemblees a partir de fragments, pour la meme raison que les
#: motifs ci-dessus.
INTERDITES: tuple[str, ...] = (
    "os" + "hi",
    "\u5ba3" + "\u5e03",
    "\u7ec6" + "\u5219",
    "\u7b14",
)


def parasite(caractere: str) -> bool:
    """Vrai si le caractere n'est pas latin et n'est pas de la ponctuation."""
    code = ord(caractere)
    if code < 0x0250:
        return False
    return any(bas <= code <= haut for bas, haut in PLAGES)


def _lignes_ajoutees() -> list[tuple[str, str]]:
    """Lignes ajoutees par le diff indexe, avec leur fichier d'origine."""
    commande = ["git", "diff", "--cached", "--unified=0", "--no-color"]
    resultat = subprocess.run(
        commande,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    lignes: list[tuple[str, str]] = []
    fichier = ""
    for ligne in resultat.stdout.splitlines():
        if ligne.startswith("+++ b/"):
            fichier = ligne[6:]
            continue
        if ligne.startswith("+") and not ligne.startswith("+++"):
            lignes.append((fichier, ligne[1:]))
    return lignes


def main() -> int:  # pragma: no cover - outil de preuve
    """Scanne les fichiers fournis, ou les lignes ajoutees du diff."""
    if len(sys.argv) > 1 and sys.argv[1] == "--diff":
        elements = _lignes_ajoutees()
        fichiers: list[Path] = []
    else:
        fichiers = [Path(argument) for argument in sys.argv[1:]]
        elements = []
        for fichier in fichiers:
            if not fichier.exists():
                continue
            texte = fichier.read_text(encoding="utf-8", errors="replace")
            elements.extend((str(fichier), ligne) for ligne in texte.splitlines())

    problemes = 0
    for origine, ligne in elements:
        for nom, motif in MOTIFS:
            for trouve in re.findall(motif, ligne):
                print(f"SECRET [{nom}] dans {origine} : {ascii(trouve[:12])}")
                problemes += 1
        for caractere in ligne:
            if parasite(caractere):
                print(
                    f"PARASITE dans {origine} : U+{ord(caractere):04X} ({ascii(caractere)})"
                )
                problemes += 1
                break
        for interdite in INTERDITES:
            if interdite in ligne:
                print(f"INTERDIT {ascii(interdite)} dans {origine}")
                problemes += 1
                break
    if problemes:
        print(f"\n{problemes} probleme(s) detecte(s)")
        return 1
    print(
        f"aucun secret ni caractere parasite detecte "
        f"({len(elements)} ligne(s) analysee(s))"
    )
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
