"""Restauration d'une sauvegarde : la preuve, pas la promesse.

Une sauvegarde dont la restauration n'a jamais été essayée n'est pas une
sauvegarde : c'est un fichier que l'on découvre le jour du sinistre. Cet
outil **fait** la restauration, sur des bases jetables, et compare ce qui
se trouve de l'autre côté.

Le protocole est volontairement simple et vérifiable à l'œil :

1. deux bases jetables sont créées, avec un suffixe unique ;
2. la base source reçoit un **marqueur** : une table, des lignes, une
   empreinte ;
3. `pg_dump` produit une sauvegarde en SQL ;
4. `psql` restaure cette sauvegarde dans la base cible ;
5. le marqueur de la base cible est comparé à celui de la source ;
6. les deux bases sont supprimées.

Aucune base de travail n'est touchée : l'outil ne peut ni lire, ni écrire
dans `workadapt` ou `workadapt_test`. Il travaille sur des bases dont le
nom commence par `workadapt_restaure_`.

Usage :

    python -m tools.verif_restauration_t9
    python -m tools.verif_restauration_t9 --garder   # pour inspecter après coup
"""

from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import psycopg

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

#: Préfixe des bases jetables créées par l'outil.
PREFIXE = "workadapt_restaure_"

#: Emplacement possible des outils PostgreSQL sur cette machine.
DOSSIERS_OUTILS = [
    Path(os.environ.get("LOCALAPPDATA", "")) / "workadapt" / "pg16" / "pgsql" / "bin",
    Path("/usr/lib/postgresql/16/bin"),
    Path("/usr/bin"),
]


class OutilsAbsents(Exception):
    """Les outils PostgreSQL ne sont pas sur cette machine."""


@dataclass
class Connexion:
    """Coordonnées de l'instance PostgreSQL à interroger."""

    host: str
    port: int
    user: str
    password: str

    def url(self, base: str) -> str:
        """URL de connexion vers une base de l'instance."""
        return (
            f"host={self.host} port={self.port} user={self.user} "
            f"password={self.password} dbname={base}"
        )


def trouver_outil(nom: str) -> str:
    """Emplacement d'un outil PostgreSQL (`pg_dump`, `psql`)."""
    trouve = shutil.which(nom)
    if trouve:
        return trouve
    for dossier in DOSSIERS_OUTILS:
        candidat = dossier / (nom + ".exe" if os.name == "nt" else nom)
        if candidat.exists():
            return str(candidat)
    raise OutilsAbsents(f"{nom} est introuvable sur cette machine.")


def executer(commande: list[str], *, env: dict[str, str] | None = None) -> None:
    """Exécute une commande et interrompt la preuve si elle échoue."""
    resultat = subprocess.run(  # noqa: S603 - commande construite ici
        commande,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        check=False,
    )
    if resultat.returncode != 0:
        raise RuntimeError(
            f"Échec de {' '.join(commande[:2])} (code {resultat.returncode}) :\n"
            f"{resultat.stdout}\n{resultat.stderr}"
        )


def creer_base(connexion: Connexion, base: str) -> None:
    """Crée une base jetable."""
    with psycopg.connect(connexion.url("postgres"), autocommit=True) as lien:
        lien.execute(f'DROP DATABASE IF EXISTS "{base}" WITH (FORCE)')
        lien.execute(f'CREATE DATABASE "{base}"')


def supprimer_base(connexion: Connexion, base: str) -> None:
    """Supprime une base jetable."""
    with psycopg.connect(connexion.url("postgres"), autocommit=True) as lien:
        lien.execute(f'DROP DATABASE IF EXISTS "{base}" WITH (FORCE)')


def peupler_source(connexion: Connexion, base: str, empreinte: str) -> None:
    """Installe le marqueur dans la base source."""
    with psycopg.connect(connexion.url(base), autocommit=True) as lien:
        lien.execute(
            """
            CREATE TABLE IF NOT EXISTS marqueur_sauvegarde (
                id serial PRIMARY KEY,
                empreinte text NOT NULL,
                cree_le timestamptz NOT NULL DEFAULT now(),
                detail text NOT NULL
            )
            """
        )
        lien.execute(
            """
            CREATE TABLE IF NOT EXISTS mesure_sauvegarde (
                id serial PRIMARY KEY,
                valeur integer NOT NULL,
                etiquette text NOT NULL
            )
            """
        )
        for index in range(5):
            lien.execute(
                "INSERT INTO marqueur_sauvegarde (empreinte, detail) VALUES (%s, %s)",
                (empreinte, f"ligne {index}"),
            )
            lien.execute(
                "INSERT INTO mesure_sauvegarde (valeur, etiquette) VALUES (%s, %s)",
                (index * 10, f"mesure {index}"),
            )


def lire_marqueur(connexion: Connexion, base: str) -> tuple[str, int, int]:
    """Relit le marqueur : empreinte, nombre de lignes, somme des mesures."""
    with psycopg.connect(connexion.url(base)) as lien, lien.cursor() as curseur:
        curseur.execute("SELECT empreinte FROM marqueur_sauvegarde ORDER BY id LIMIT 1")
        ligne = curseur.fetchone()
        empreinte = str(ligne[0]) if ligne else ""
        curseur.execute("SELECT count(*) FROM marqueur_sauvegarde")
        nb_marqueurs = int(curseur.fetchone()[0])
        curseur.execute("SELECT coalesce(sum(valeur), 0) FROM mesure_sauvegarde")
        somme = int(curseur.fetchone()[0])
    return empreinte, nb_marqueurs, somme


def restaurer(connexion: Connexion, base: str, dump: Path) -> None:
    """Restaure une sauvegarde SQL dans la base cible."""
    env = dict(os.environ)
    env["PGPASSWORD"] = connexion.password
    executer(
        [
            trouver_outil("psql"),
            "-h",
            connexion.host,
            "-p",
            str(connexion.port),
            "-U",
            connexion.user,
            "-d",
            base,
            "-v",
            "ON_ERROR_STOP=1",
            "-q",
            "-f",
            str(dump),
        ],
        env=env,
    )


def verifier(connexion: Connexion, *, garder: bool = False) -> bool:
    """Exécute la preuve complète. Renvoie `True` si elle est concluante."""
    suffixe = uuid.uuid4().hex[:8]
    source = f"{PREFIXE}src_{suffixe}"
    cible = f"{PREFIXE}dst_{suffixe}"
    empreinte = hashlib.sha256(f"{source}:{datetime.now(UTC).isoformat()}".encode()).hexdigest()

    dossier = Path(tempfile.mkdtemp(prefix="workadapt-restauration-"))
    dump = dossier / f"{source}.sql"

    print(f"Base source jetable : {source}")
    print(f"Base cible jetable  : {cible}")
    print(f"Empreinte du marqueur: {empreinte[:16]}")

    try:
        creer_base(connexion, source)
        creer_base(connexion, cible)
        peupler_source(connexion, source, empreinte)

        env = dict(os.environ)
        env["PGPASSWORD"] = connexion.password
        executer(
            [
                trouver_outil("pg_dump"),
                "-h",
                connexion.host,
                "-p",
                str(connexion.port),
                "-U",
                connexion.user,
                "-d",
                source,
                "--no-owner",
                "--no-privileges",
                "-f",
                str(dump),
            ],
            env=env,
        )
        taille = dump.stat().st_size
        print(f"Sauvegarde produite : {dump.name} ({taille:,} octets)".replace(",", " "))

        restaurer(connexion, cible, dump)

        empreinte_source, lignes_source, somme_source = lire_marqueur(connexion, source)
        empreinte_cible, lignes_cible, somme_cible = lire_marqueur(connexion, cible)

        print(f"Source : {lignes_source} ligne(s) de marqueur, somme des mesures {somme_source}")
        print(f"Cible  : {lignes_cible} ligne(s) de marqueur, somme des mesures {somme_cible}")

        ok = (
            empreinte_source == empreinte_cible == empreinte
            and lignes_source == lignes_cible
            and somme_source == somme_cible
            and lignes_source > 0
        )
        if not ok:
            print("ÉCHEC : la base restaurée ne correspond pas à la base source.")
        else:
            print("SUCCÈS : la restauration restitue exactement les données sauvegardées.")
        return ok
    finally:
        if garder:
            print(f" Bases conservées : {source}, {cible}")
            print(f" Sauvegarde conservée : {dump}")
        else:
            for base in (source, cible):
                try:
                    supprimer_base(connexion, base)
                except Exception as erreur:  # pragma: no cover - nettoyage
                    print(f"  (nettoyage impossible de {base} : {erreur})")
            shutil.rmtree(dossier, ignore_errors=True)


def main(argv: list[str] | None = None) -> int:
    """Point d'entrée de l'outil."""
    analyseur = argparse.ArgumentParser(description=__doc__)
    analyseur.add_argument("--host", default=os.environ.get("PGHOST", "127.0.0.1"))
    analyseur.add_argument("--port", type=int, default=int(os.environ.get("PGPORT", "5433")))
    analyseur.add_argument("--user", default=os.environ.get("PGUSER", "workadapt"))
    analyseur.add_argument("--password", default=os.environ.get("PGPASSWORD", "workadapt_dev"))
    analyseur.add_argument(
        "--garder",
        action="store_true",
        help="ne pas supprimer les bases jetables ni la sauvegarde",
    )
    arguments = analyseur.parse_args(argv)

    connexion = Connexion(
        host=arguments.host,
        port=arguments.port,
        user=arguments.user,
        password=arguments.password,
    )

    try:
        trouver_outil("pg_dump")
        trouver_outil("psql")
    except OutilsAbsents as erreur:
        print(f"IMPOSSIBLE : {erreur}")
        return 2

    try:
        concluant = verifier(connexion, garder=arguments.garder)
    except Exception as erreur:
        print(f"ÉCHEC : {erreur}")
        return 1
    return 0 if concluant else 1


if __name__ == "__main__":
    raise SystemExit(main())
