"""Scan de secrets : ce qui ne doit jamais entrer dans le dépôt.

Un secret dans un dépôt est un secret **perdu** : l'historique Git le
conserve, et le retirer plus tard ne le retire pas. Ce contrôle est donc
exécuté en intégration continue, à chaque version.

Il cherche cinq choses :

1. les **clés de fournisseurs** bien connues (Groq, OpenAI, Anthropic,
   GitHub, Slack, Stripe, AWS, Google) ;
2. les **blocs de clé privée** et les **jetons JWT** ;
3. les **URL porteuses d'identifiants** (un identifiant et un mot de
   passe insérés avant l'hôte) ;
4. les **littéraux affectés à une variable sensible** (`GROQ_API_KEY`,
   `JWT_SECRET`, `MFA_ENCRYPTION_KEY`, `SEED_PASSWORD`…) ;
5. les **littéraux à forte entropie** affectés à un nom qui ressemble à
   un secret (`api_key`, `token`, `password`…).

Il vérifie enfin qu'aucun fichier `.env` n'est suivi par Git : un `.env`
suivi, c'est une clé Groq et un secret de signature publiés.

Un scanner qui crie au loup ne sert à rien : les valeurs **publiques par
construction** — mot de passe du jeu de démonstration, secret de
développement refusé en production par la garde de démarrage, mot de
passe de la base locale, faux secret de test — sont déclarées dans
`VALEURS_PUBLIQUES`, avec la raison pour laquelle elles ne sont pas des
secrets. Toute autre valeur est signalée.

Usage :
    python -m tools.scan_secrets_t9
"""

from __future__ import annotations

import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

#: Racine du dépôt (le parent de `backend`).
RACINE = Path(__file__).resolve().parents[2]

#: Valeurs publiques par construction : ce ne sont pas des secrets.
#:
#: Elles sont listées **explicitement**, avec leur raison : une valeur
#: non reconnue n'est jamais acceptée silencieusement.
VALEURS_PUBLIQUES: dict[str, str] = {
    "Demo2026!": "mot de passe du jeu de démonstration, public par construction",
    "MotDePasse2026!": "mot de passe du test d'inscription, public par construction",
    "MotDePasseSolide2026!": "mot de passe de test, public par construction",
    "password": "mot de passe de la recette locale, documenté dans le README",
    "dev-only-secret-workadapt-local-2026-change-me": (
        "secret de développement, refusé en production par la garde de démarrage"
    ),
    "workadapt": "identifiant et mot de passe de la base d'intégration continue",
    "workadapt_dev": "mot de passe de la base PostgreSQL locale, hors dépôt",
    "change-me": "valeur de remplacement explicite, pas un secret",
    "CLE_FERNET_DE_TEST": "faux secret de test, sans valeur réelle",
    "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567": "secret TOTP de test, sans valeur réelle",
    "pas-une-cle-fernet": "valeur de test volontairement invalide",
}

#: Une valeur ne ressemble à un secret que si elle est compacte et sans
#: espace : un texte en français ou une valeur de remplacement
#: (« <jeton affiché par la commande> ») n'est pas un secret.
MOTIF_PAREIL_UN_SECRET = re.compile(r"^[A-Za-z0-9+/=_\-.:]{16,}$")

#: Motifs de clés de fournisseurs connus.
MOTIFS_FOURNISSEURS: list[tuple[str, str]] = [
    ("clé Groq", r"\bgsk_[A-Za-z0-9]{20,}"),
    ("clé OpenAI", r"\bsk-(?:proj-)?[A-Za-z0-9_-]{24,}"),
    ("clé Anthropic", r"\bsk-ant-[A-Za-z0-9_-]{20,}"),
    ("clé GitHub", r"\bgh[pousr]_[A-Za-z0-9]{20,}"),
    ("clé Slack", r"\bxox[baprs]-[A-Za-z0-9-]{12,}"),
    ("clé Stripe", r"\b(?:sk|rk)_live_[A-Za-z0-9]{16,}"),
    ("clé AWS", r"\b(?:AKIA|ASIA)[0-9A-Z]{16}"),
    ("clé Google", r"\bAIza[0-9A-Za-z_-]{35}"),
    ("clé Azure", r"\bAccountKey=[A-Za-z0-9+/=]{40,}"),
]

#: Motifs de secrets d'une autre nature.
MOTIFS_AUTRES: list[tuple[str, str]] = [
    ("clé privée", r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP )?PRIVATE KEY-----"),
    ("jeton JWT", r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}"),
]

#: URL porteuse d'identifiants : le mot de passe est le groupe 2.
MOTIF_URL_IDENTIFIANTS = re.compile(r"\b[a-z][a-z0-9+.-]*://([^\s/:@]+):([^\s/@]{3,})@")

#: Variables dont la valeur affectée est un secret.
VARIABLES_SENSIBLES = (
    "GROQ_API_KEY",
    "JWT_SECRET",
    "MFA_ENCRYPTION_KEY",
    "SEED_PASSWORD",
    "DATABASE_URL",
    "TEST_DATABASE_URL",
)

#: Longueur minimale d'une chaîne à forte entropie, pour un nom de secret.
LONGUEUR_ENTROPIE = 32

#: Motif d'une affectation de variable sensible, avec un littéral cité.
MOTIF_AFFECTATION = re.compile(
    r"(?i)\b(" + "|".join(VARIABLES_SENSIBLES) + r")\b\s*=\s*[\"']([^\"'\n]{8,})[\"']"
)

#: Motif d'une affectation à un nom qui ressemble à un secret, avec un littéral cité.
MOTIF_NOM_SENSIBLE = re.compile(
    r"(?i)\b([A-Za-z0-9_]*(?:secret|token|api[_-]?key|password|passwd|mot_de_passe)"
    r"[A-Za-z0-9_]*)\b\s*=\s*[\"']([^\"'\n]{" + str(LONGUEUR_ENTROPIE) + r",})[\"']"
)

#: Extensions de fichiers ignorées : binaires, images, archives.
EXTENSIONS_IGNOREES = {
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".ico",
    ".pdf",
    ".zip",
    ".gz",
    ".woff",
    ".woff2",
    ".ttf",
    ".eot",
    ".exe",
    ".dll",
    ".pyc",
    ".so",
    ".dylib",
    ".mp4",
    ".webm",
}

#: Taille maximale d'un fichier analysé (octets).
TAILLE_MAXIMALE = 2_000_000


@dataclass(frozen=True)
class Signalement:
    """Un secret trouvé dans un fichier."""

    fichier: str
    ligne: int
    nature: str
    extrait: str

    def decrire(self) -> str:
        """Description lisible, pour le journal et l'annotation CI."""
        extrait = self.extrait
        if len(extrait) > 12:
            extrait = f"{extrait[:6]}…{extrait[-4:]}"
        return f"{self.fichier}:{self.ligne} : {self.nature} ({extrait})"


def fichiers_suivis() -> list[Path]:
    """Fichiers suivis par Git, dans le dépôt."""
    try:
        sortie = subprocess.run(  # noqa: S603 - commande construite ici
            ["git", "-C", str(RACINE), "ls-files", "-z"],
            capture_output=True,
            check=False,
        )
    except FileNotFoundError:
        return []
    if sortie.returncode != 0:
        return []
    chemins = [RACINE / decode for decode in sortie.stdout.decode("utf-8").split("\0") if decode]
    return [chemin for chemin in chemins if chemin.is_file()]


def est_public(valeur: str) -> bool:
    """Vrai si la valeur est connue comme publique par construction."""
    nettoyee = valeur.strip().strip("\"'")
    if nettoyee in VALEURS_PUBLIQUES:
        return True
    return any(public in nettoyee for public in VALEURS_PUBLIQUES)


def _nom_lisible(fichier: Path) -> str:
    """Chemin relatif au dépôt, ou chemin tel quel s'il est ailleurs.

    `analyser` est aussi appelé sur des fichiers hors dépôt (tests,
    contrôles ponctuels) : un chemin absolu ne doit pas faire échouer le
    scan, il doit rester lisible dans le signalement.
    """
    try:
        return fichier.resolve().relative_to(RACINE).as_posix()
    except ValueError:
        return fichier.as_posix()


def _signalement(fichier: Path, texte: str, position: int, nature: str, extrait: str):
    """Construit un signalement, avec sa ligne."""
    return Signalement(
        fichier=_nom_lisible(fichier),
        ligne=texte.count("\n", 0, position) + 1,
        nature=nature,
        extrait=extrait,
    )


def analyser(fichier: Path, texte: str) -> list[Signalement]:
    """Cherche les secrets d'un fichier."""
    trouves: list[Signalement] = []

    for nom, motif in MOTIFS_FOURNISSEURS + MOTIFS_AUTRES:
        for correspondance in re.finditer(motif, texte):
            extrait = correspondance.group(0)
            if est_public(extrait):
                continue
            trouves.append(_signalement(fichier, texte, correspondance.start(), nom, extrait))

    # URL porteuses d'identifiants : c'est le mot de passe qui est le secret.
    for correspondance in MOTIF_URL_IDENTIFIANTS.finditer(texte):
        mot_de_passe = correspondance.group(2)
        if est_public(mot_de_passe):
            continue
        trouves.append(
            _signalement(
                fichier,
                texte,
                correspondance.start(),
                "mot de passe dans une URL",
                correspondance.group(0),
            )
        )

    for motif, nature in (
        (MOTIF_AFFECTATION, "valeur de variable sensible"),
        (MOTIF_NOM_SENSIBLE, "secret à forte entropie"),
    ):
        for correspondance in motif.finditer(texte):
            valeur = correspondance.group(2)
            if "://" in valeur:
                # Une URL est déjà contrôlée par le motif des identifiants.
                continue
            if not MOTIF_PAREIL_UN_SECRET.match(valeur):
                # Un texte, une phrase ou une valeur de remplacement : ce
                # n'est pas un secret, et le signaler rendrait le scan
                # illisible.
                continue
            if est_public(valeur):
                continue
            trouves.append(_signalement(fichier, texte, correspondance.start(), nature, valeur))

    return trouves


def main() -> int:
    """Scanne le dépôt et renvoie 0 si aucun secret n'a été trouvé."""
    fichiers = fichiers_suivis()
    if not fichiers:
        print("Aucun fichier suivi par Git n'a pu être lu : le scan est inexploitable.")
        return 2

    signalements: list[Signalement] = []
    env_suivis: list[str] = []

    for fichier in fichiers:
        if fichier.suffix.lower() in EXTENSIONS_IGNOREES:
            continue
        if fichier.stat().st_size > TAILLE_MAXIMALE:
            continue
        nom = fichier.relative_to(RACINE).as_posix()
        if nom == ".env" or nom.endswith("/.env"):
            env_suivis.append(nom)
        octets = fichier.read_bytes()
        if b"\x00" in octets[:4096]:
            continue
        try:
            texte = octets.decode("utf-8")
        except UnicodeDecodeError:
            continue
        signalements.extend(analyser(fichier, texte))

    print(f"fichiers analysés : {len(fichiers)}")
    print(f"valeurs publiques reconnues : {len(VALEURS_PUBLIQUES)}")
    print()

    if env_suivis:
        print("PROBLEME : un fichier .env est suivi par Git :")
        for nom in env_suivis:
            print(f"  {nom}")
        print()

    if signalements:
        print("PROBLEME : secrets potentiels dans le dépôt :")
        for signalement in signalements:
            print(f"  {signalement.decrire()}")
        print()
        print(
            "Un secret détecté doit être retiré du dépôt, changé chez son "
            "fournisseur, et l'historique réécrit si le dépôt est public."
        )
        return 1

    print("OK : aucun secret détecté dans les fichiers suivis par Git.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
