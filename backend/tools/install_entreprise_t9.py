"""Installation d'une nouvelle entreprise : reproductible, sans secret en clair.

L'installation d'un client ne doit pas dépendre d'une manipulation manuelle
de la base : elle est **scriptée**, reproductible, et elle refuse de laisser
un secret par défaut.

La commande fait, dans l'ordre :

1. la création de la base PostgreSQL, si elle n'existe pas ;
2. l'application des migrations Alembic ;
3. la création de l'organisation de l'installation (mono-entreprise V1) ;
4. l'écriture de la **version initiale** du catalogue des outils ;
5. le provisionnement du compte administrateur, avec un mot de passe
   **unique et à changer** ;
6. l'écriture du fichier `.env` de l'installation, avec un secret de
   signature **généré** — jamais une valeur par défaut.

Usage :

    python -m tools.install_entreprise_t9 \\
        --nom "Entreprise SA" --email-admin admin@exemple.fr

Le mot de passe provisoire est affiché **une seule fois** : il n'est
écrit ni dans la base (seul son hachage l'est), ni dans un fichier, ni
dans le journal d'audit.

Rejouer l'installation **réinitialise** le mot de passe du compte
administrateur : c'est le comportement attendu d'un installateur, qui
livre un accès initial et non un mot de passe durable.

L'URL de la base est reprise de la **configuration de l'installation**
(`DATABASE_URL`), et seule le nom de la base est remplacé : la machine
d'installation décide de l'hôte, du port et des identifiants, l'outil ne
les invente pas.
"""

from __future__ import annotations

import argparse
import json
import os
import secrets
import string
import sys
from pathlib import Path

import psycopg

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

#: Racine du backend, pour retrouver la configuration Alembic.
RACINE = Path(__file__).resolve().parents[1]

#: Longueur du mot de passe provisoire généré.
LONGUEUR_MOT_DE_PASSE = 24

#: Slug de l'organisation de l'installation.
#:
#: Le produit est mono-entreprise : une installation porte une seule
#: organisation, dont le slug est celui attendu par le code. Le nom
#: commercial, lui, est libre.
SLUG_INSTALLATION = "default"

#: Origine inscrite sur la première version du catalogue.
ORIGINE_CATALOGUE_INITIALE = "INITIAL"


class InstallationRefusee(Exception):
    """L'installation a été refusée : la demande exige une décision humaine."""


def mot_de_passe_provisoire() -> str:
    """Génère un mot de passe unique, lisible et à usage unique."""
    alphabet = string.ascii_letters + string.digits + "-_"
    return "".join(secrets.choice(alphabet) for _ in range(LONGUEUR_MOT_DE_PASSE))


def secret_signature() -> str:
    """Génère un secret de signature de jetons, propre à l'installation."""
    return secrets.token_urlsafe(48)


def url_configuree() -> str:
    """URL de connexion de l'installation, telle qu'elle est configurée.

    La variable d'environnement `DATABASE_URL` prime : c'est elle que
    l'exploitant impose au lancement. À défaut, la configuration
    applicative est utilisée (le fichier `backend/.env`).
    """
    brute = os.environ.get("DATABASE_URL")
    if brute:
        return brute
    from app.core.config import settings

    return str(settings.database_url)


def url_de_base(base: str) -> str:
    """URL de la base demandée, dans la configuration de l'installation."""
    from sqlalchemy.engine import make_url

    return make_url(url_configuree()).set(database=base).render_as_string(hide_password=False)


def _chaine_psycopg(url, base: str) -> str:
    """Chaîne de connexion psycopg, pour une base de l'instance."""
    return (
        f"host={url.host or '127.0.0.1'} "
        f"port={url.port or 5432} "
        f"user={url.username or ''} "
        f"password={url.password or ''} "
        f"dbname={base}"
    )


def creer_base_si_absente(base: str) -> bool:
    """Crée la base si elle n'existe pas. Renvoie `True` si elle a été créée."""
    from sqlalchemy.engine import make_url

    url = make_url(url_configuree())
    with psycopg.connect(_chaine_psycopg(url, "postgres"), autocommit=True) as lien:
        existe = lien.execute("SELECT 1 FROM pg_database WHERE datname = %s", (base,)).fetchone()
        if existe:
            return False
        lien.execute(f'CREATE DATABASE "{base}"')
    return True


def appliquer_migrations(url: str) -> None:
    """Applique toutes les migrations à la base visée."""
    from alembic import command
    from alembic.config import Config

    configuration = Config(str(RACINE / "alembic.ini"))
    configuration.set_main_option("script_location", str(RACINE / "migrations"))
    configuration.set_main_option("sqlalchemy.url", url)
    command.upgrade(configuration, "head")


def _valeur(lignes: list[str], nom: str) -> str | None:
    """Valeur d'une variable dans un fichier `.env` lu ligne à ligne."""
    prefixe = f"{nom}="
    for ligne in lignes:
        if ligne.startswith(prefixe):
            return ligne[len(prefixe) :].strip()
    return None


def ecrire_env(
    chemin: Path,
    *,
    url: str,
    origine: str | None,
    secret: str,
    forcer_secret: bool = False,
) -> None:
    """Écrit le fichier `.env` de l'installation.

    Les valeurs déjà présentes sont **conservées** : le fichier peut avoir
    été ajusté à la main (clé Groq, origines CORS). Seules la base et le
    secret de signature sont posés.

    Un secret de signature déjà personnalisé n'est **jamais** écrasé
    silencieusement : l'écraser invaliderait toutes les sessions de
    l'installation. L'installation est donc refusée, sauf demande
    explicite.
    """
    lignes: list[str] = []
    if chemin.exists():
        lignes = chemin.read_text(encoding="utf-8").splitlines()

    from app.core.production_guard import SECRET_DEVELOPPEMENT

    existant = _valeur(lignes, "JWT_SECRET")
    if existant and existant != SECRET_DEVELOPPEMENT and not forcer_secret:
        raise InstallationRefusee(
            f"Le fichier {chemin} contient déjà un secret de signature personnalisé. "
            "L'écraser invaliderait les sessions en cours : utilisez --forcer-secret "
            "pour le faire volontairement."
        )

    def _remplacer(nom: str, valeur: str) -> None:
        for index, ligne in enumerate(lignes):
            if ligne.startswith(f"{nom}="):
                lignes[index] = f"{nom}={valeur}"
                return
        lignes.append(f"{nom}={valeur}")

    _remplacer("DATABASE_URL", url)
    _remplacer("JWT_SECRET", secret)
    lignes.extend(
        [
            "",
            "# --- Installation d'entreprise -------------------------------------",
            f"# Entreprise : {origine or 'à renseigner'}",
            "# Le secret de signature ci-dessus est propre à cette installation.",
            "# Il n'a jamais de valeur par défaut : le changer n'est pas une option.",
        ]
    )
    chemin.write_text("\n".join(lignes) + "\n", encoding="utf-8")


def installer(
    *,
    nom: str,
    email_admin: str,
    base: str,
    env: Path,
    mot_de_passe: str | None,
    nom_admin: str | None = None,
    forcer_secret: bool = False,
) -> str:
    """Exécute l'installation et renvoie le mot de passe provisoire."""
    from sqlalchemy import create_engine, select
    from sqlalchemy.engine import make_url
    from sqlalchemy.orm import sessionmaker

    url = url_de_base(base)

    # L'installateur construit **son** moteur, sur la base demandée.
    #
    # Le moteur de l'application (`app.core.db`) est créé à l'import, sur
    # l'URL de la configuration du poste : s'y fier reviendrait à
    # installer l'entreprise dans la base de développement, par accident.
    # Ici, la cible est explicite, et elle est vérifiée avant tout
    # écrit. La session reste `SessionCloisonnee` : l'installation
    # elle-même est cloisonnée comme le reste du produit.
    from app.core.tenant import SessionCloisonnee, poser_organization
    from app.db.admin import provisionner
    from app.models import CatalogueVersion, Organization
    from app.services import catalogue

    moteur = create_engine(url, pool_pre_ping=True, future=True)
    cible = make_url(url)
    if cible.database != base:
        raise InstallationRefusee(
            f"Le moteur pointe sur la base {cible.database!r} au lieu de {base!r}."
        )
    SessionLocale = sessionmaker(
        bind=moteur,
        class_=SessionCloisonnee,
        autoflush=False,
        expire_on_commit=False,
    )

    provisoire = mot_de_passe or mot_de_passe_provisoire()

    with SessionLocale() as session:
        organisation = session.scalar(
            select(Organization).where(Organization.slug == SLUG_INSTALLATION)
        )
        if organisation is None:
            organisation = Organization(slug=SLUG_INSTALLATION, name=nom)
            session.add(organisation)
            session.flush()
        else:
            organisation.name = nom
        session.commit()
        poser_organization(organisation.id)

        # Version **initiale** du catalogue : l'historique commence à
        # l'installation, et l'empreinte est celle du catalogue embarqué.
        version = session.scalar(select(CatalogueVersion).order_by(CatalogueVersion.created_at))
        if version is None:
            contenu = json.loads(
                json.dumps(catalogue.catalogue_courant().contenu, ensure_ascii=False)
            )
            session.add(
                CatalogueVersion(
                    version=catalogue.version(),
                    sha256=catalogue.empreinte(),
                    contenu=contenu,
                    origine=ORIGINE_CATALOGUE_INITIALE,
                    note="Catalogue initial de l'installation",
                )
            )
            session.commit()

        # Le compte administrateur est provisionné par le service
        # existant : l'installateur ne réécrit pas la règle, il l'appelle.
        compte, message = provisionner(
            session,
            email=email_admin.strip().lower(),
            password=provisoire,
            full_name=(nom_admin or email_admin.split("@")[0]).strip(),
            department=None,
            job_title=None,
            force=True,
        )
        if compte is None:
            raise InstallationRefusee(message)

    ecrire_env(
        env,
        url=url,
        origine=nom,
        secret=secret_signature(),
        forcer_secret=forcer_secret,
    )
    return provisoire


def main(argv: list[str] | None = None) -> int:
    """Point d'entrée de l'installateur."""
    analyseur = argparse.ArgumentParser(description=__doc__)
    analyseur.add_argument("--nom", required=True, help="raison sociale de l'entreprise")
    analyseur.add_argument(
        "--email-admin", required=True, help="adresse e-mail du compte administrateur initial"
    )
    analyseur.add_argument(
        "--nom-admin", default=None, help="nom complet affiché du compte administrateur"
    )
    analyseur.add_argument("--base", default="workadapt", help="nom de la base PostgreSQL")
    analyseur.add_argument(
        "--env",
        default=str(RACINE / ".env"),
        help="fichier .env à écrire (défaut : backend/.env)",
    )
    analyseur.add_argument(
        "--mot-de-passe",
        default=None,
        help="mot de passe provisoire (défaut : généré, à changer à la première connexion)",
    )
    analyseur.add_argument(
        "--creer-base",
        action="store_true",
        help="créer la base si elle n'existe pas encore",
    )
    analyseur.add_argument(
        "--forcer-secret",
        action="store_true",
        help="écraser un secret de signature déjà personnalisé dans le fichier .env",
    )
    arguments = analyseur.parse_args(argv)

    try:
        url = url_de_base(arguments.base)

        if arguments.creer_base:
            cree = creer_base_si_absente(arguments.base)
            print(f"Base « {arguments.base} » : {'créée' if cree else 'déjà présente'}.")

        appliquer_migrations(url)
        print("Migrations appliquées.")

        provisoire = installer(
            nom=arguments.nom,
            email_admin=arguments.email_admin,
            base=arguments.base,
            env=Path(arguments.env),
            mot_de_passe=arguments.mot_de_passe,
            nom_admin=arguments.nom_admin,
            forcer_secret=arguments.forcer_secret,
        )
    except InstallationRefusee as erreur:
        print(f"INSTALLATION REFUSÉE : {erreur}")
        return 2
    except Exception as erreur:
        print(f"ÉCHEC de l'installation : {erreur}")
        return 1

    print("")
    print("Installation terminée.")
    print(f"  Entreprise       : {arguments.nom}")
    print(f"  Base             : {arguments.base}")
    print(f"  Administrateur   : {arguments.email_admin}")
    print(f"  Mot de passe     : {provisoire}")
    print("")
    print("  Ce mot de passe est PROVISOIRE : il doit être changé à la")
    print("  première connexion. Il n'est stocké qu'en clair dans cette")
    print("  sortie : la base n'en conserve que le hachage.")
    print(f"  Configuration    : {arguments.env}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
