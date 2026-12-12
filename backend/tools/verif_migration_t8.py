"""Vérification de la migration T8 : veille technologique et catalogue versionné.

La migration `a8b9c0d1e234` ajoute trois tables et une colonne :

- `catalogue_versions` — l'**historique** du catalogue des outils. Elle est
  **globale**, comme `skills` : le catalogue est une référence du produit,
  pas une donnée d'entreprise ;
- `catalogue_proposals` — les propositions d'outils à revoir. Elles sont
  **cloisonnées** : une entreprise voit ses propositions, pas celles des
  autres ;
- `web_search_runs` — le **journal** des recherches web. Il est
  cloisonné, et c'est lui qui porte le décompte du budget de requêtes ;
- `skill_gaps.catalogue_version` — la version du catalogue **citée** par
  l'analyse qui a produit l'inférence.

Ce script vérifie, sur la base indiquée :

1. que les tables et la colonne existent, avec les bons types et les
   bonnes valeurs par défaut ;
2. que le **cloisonnement** est en place : `organization_id` est non
   nul, la clé étrangère est en `RESTRICT`, et l'index unique partiel ne
   porte qu'une proposition en attente par outil et par entreprise ;
3. que le catalogue est **global** : il ne porte pas de colonne
   d'organisation ;
4. que **le cycle upgrade → downgrade → upgrade est réversible** et
   qu'**aucune ligne** n'a été perdue pendant ce cycle.

Le cycle est réellement exécuté par l'outil : la réversibilité n'est pas
affirmée, elle est **prouvée** sur la base de recette.

Usage :
    python -m tools.verif_migration_t8 [url_de_base]
"""

from __future__ import annotations

import sys
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

#: Révision attendue après l'upgrade.
REVISION = "a8b9c0d1e234"

#: Révision précédente : cible du downgrade.
REVISION_PRECEDENTE = "f7a8b9c0d123"

#: Racine du dépôt (le fichier `alembic.ini` s'y trouve).
RACINE = Path(__file__).resolve().parents[2]

#: Tables créées par la migration.
TABLES = ("catalogue_versions", "catalogue_proposals", "web_search_runs")

#: Tables attendues **cloisonnées**.
TABLES_CLOISONNEES = ("catalogue_proposals", "web_search_runs")

#: Table attendue **globale**.
TABLES_GLOBALES = ("catalogue_versions",)


def _config(url: str) -> Config:
    """Configuration Alembic pointant sur la base demandée."""
    config = Config(str(RACINE / "backend" / "alembic.ini"))
    config.set_main_option("script_location", str(RACINE / "backend" / "migrations"))
    config.set_main_option("sqlalchemy.url", url)
    return config


def _etat(engine) -> dict[str, object]:
    """Relit l'état du schéma et des données sur les tables de la veille.

    L'état est relu **après un downgrade** aussi : les tables de la veille
    n'existent plus à ce moment-là, et le relevé doit alors s'en passer
    au lieu d'échouer.
    """
    with engine.connect() as connexion:
        version = connexion.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
        tables = (
            connexion.execute(
                text(
                    "SELECT table_name FROM information_schema.tables "
                    "WHERE table_schema = 'public' AND table_name IN "
                    "('catalogue_versions', 'catalogue_proposals', 'web_search_runs') "
                    "ORDER BY table_name"
                )
            )
            .scalars()
            .all()
        )
        colonnes = connexion.execute(
            text(
                "SELECT table_name, column_name, is_nullable, column_default, "
                "udt_name FROM information_schema.columns "
                "WHERE table_name IN "
                "('catalogue_versions', 'catalogue_proposals', 'web_search_runs', "
                "'skill_gaps') "
                "AND (table_name <> 'skill_gaps' OR column_name = 'catalogue_version') "
                "ORDER BY table_name, column_name"
            )
        ).all()
        contraintes = connexion.execute(
            text(
                "SELECT conname, pg_get_constraintdef(oid) FROM pg_constraint "
                "WHERE conname LIKE '%catalogue_proposals%' "
                "OR conname LIKE '%web_search_runs%' "
                "OR conname LIKE '%catalogue_versions%' "
                "ORDER BY conname"
            )
        ).all()
        index = connexion.execute(
            text(
                "SELECT indexname, indexdef FROM pg_indexes "
                "WHERE tablename IN "
                "('catalogue_versions', 'catalogue_proposals', 'web_search_runs') "
                "ORDER BY indexname"
            )
        ).all()
        # Après un downgrade, les tables de la veille n'existent plus : le
        # comptage doit alors être nul, pas une erreur.
        compte = {"versions": 0, "propositions": 0, "recherches": 0, "ecarts": 0}
        for cle, table in (
            ("versions", "catalogue_versions"),
            ("propositions", "catalogue_proposals"),
            ("recherches", "web_search_runs"),
        ):
            if table in tables:
                compte[cle] = connexion.execute(text(f"SELECT count(*) FROM {table}")).scalar_one()
        compte["ecarts"] = connexion.execute(text("SELECT count(*) FROM skill_gaps")).scalar_one()
    return {
        "version": version,
        "tables": tables,
        "colonnes": colonnes,
        "contraintes": contraintes,
        "index": index,
        "versions": compte["versions"],
        "propositions": compte["propositions"],
        "recherches": compte["recherches"],
        "ecarts": compte["ecarts"],
    }


def main() -> int:
    # La console Windows encode en cp1252 : les caractères accentués et la
    # flèche du message de remise à niveau y sont illisibles. On force
    # l'UTF-8, sinon l'outil échoue sur une ligne d'affichage.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    if len(sys.argv) > 1:
        url = sys.argv[1]
        engine = create_engine(make_url(url))
    else:
        from app.core.db import engine  # noqa: PLC0415

        # `str(engine.url)` masque le mot de passe : Alembic en a besoin
        # pour se connecter réellement.
        url = engine.url.render_as_string(hide_password=False)

    problemes: list[str] = []

    print(f"base vérifiée              : {url}")
    config = _config(url)

    # L'outil est **rejouable** : il remet d'abord le schéma à la
    # révision attendue. Une exécution précédente interrompue ne doit pas
    # laisser la preuve dans un état qui la rendrait invalide.
    with engine.connect() as connexion:
        version_depart = connexion.execute(
            text("SELECT version_num FROM alembic_version")
        ).scalar_one()
    if version_depart != REVISION:
        print(f"version au départ           : {version_depart} -> remise à niveau")
        command.upgrade(config, REVISION)

    etat_avant = _etat(engine)
    print(f"version du schéma           : {etat_avant['version']}")
    print(f"tables présentes            : {list(etat_avant['tables'])}")
    print(f"versions du catalogue       : {etat_avant['versions']}")
    print(f"propositions                : {etat_avant['propositions']}")
    print(f"recherches web              : {etat_avant['recherches']}")
    print(f"écarts en base              : {etat_avant['ecarts']}")
    for table, nom, nullable, defaut, udt in etat_avant["colonnes"]:
        print(f"colonne {table}.{nom:22s} : nullable={nullable} défaut={defaut} type={udt}")
    for nom, definition in etat_avant["contraintes"]:
        print(f"contrainte {nom:46s} : {definition}")
    for nom, _definition in etat_avant["index"]:
        print(f"index {nom}")

    if etat_avant["version"] != REVISION:
        problemes.append("le schéma n'est pas à la révision attendue")
    manquantes = [table for table in TABLES if table not in set(etat_avant["tables"])]
    if manquantes:
        problemes.append(f"tables absentes : {', '.join(manquantes)}")

    colonnes = {(ligne[0], ligne[1]): ligne for ligne in etat_avant["colonnes"]}
    for table in TABLES_CLOISONNEES:
        ligne = colonnes.get((table, "organization_id"))
        if ligne is None:
            problemes.append(f"{table} n'a pas de colonne organization_id")
            continue
        if ligne[2] != "NO":
            problemes.append(f"{table}.organization_id est nullable : le cloisonnement est rompu")
    for table in TABLES_GLOBALES:
        if (table, "organization_id") in colonnes:
            problemes.append(
                f"{table} porte organization_id : le catalogue est global, "
                "pas une donnée d'entreprise"
            )

    definitions = {nom: definition for nom, definition in etat_avant["contraintes"]}
    for table in TABLES_CLOISONNEES:
        cle = f"fk_{table}_organization_id_organizations"
        if "RESTRICT" not in definitions.get(cle, ""):
            problemes.append(f"la clé étrangère de {table} n'est pas en RESTRICT")

    index = {nom: definition for nom, definition in etat_avant["index"]}
    partiel = index.get("uq_catalogue_proposals_pending", "")
    if "UNIQUE" not in partiel:
        problemes.append("l'index unique partiel des propositions en attente est absent")
    if "WHERE" not in partiel or "PENDING" not in partiel:
        problemes.append(
            "l'index unique partiel ne porte pas la condition PENDING : "
            "une proposition décidée ne doit plus bloquer l'outil"
        )
    if "organization_id" not in partiel:
        problemes.append(
            "l'index unique partiel ne porte pas organization_id : "
            "le cloisonnement n'est pas respecté"
        )

    if ("skill_gaps", "catalogue_version") not in colonnes:
        problemes.append("la colonne skill_gaps.catalogue_version est absente")

    print()
    print("=" * 76)
    print("CYCLE REVERSIBLE - UPGRADE / DOWNGRADE / UPGRADE")
    print("=" * 76)
    command.downgrade(config, REVISION_PRECEDENTE)
    etat_medio = _etat(engine)
    print(f"après downgrade            : {etat_medio['version']}")
    print(f"écarts en base              : {etat_medio['ecarts']}")
    if etat_medio["version"] != REVISION_PRECEDENTE:
        problemes.append("le downgrade n'a pas atteint la révision précédente")
    if etat_medio["ecarts"] != etat_avant["ecarts"]:
        problemes.append(
            f"des lignes ont été perdues pendant le downgrade "
            f"({etat_avant['ecarts']} → {etat_medio['ecarts']})"
        )
    if etat_medio["tables"]:
        problemes.append(
            f"des tables de veille subsistent après le downgrade : {list(etat_medio['tables'])}"
        )

    command.upgrade(config, REVISION)
    etat_apres = _etat(engine)
    print(f"après upgrade              : {etat_apres['version']}")
    print(f"écarts en base              : {etat_apres['ecarts']}")
    print(f"versions du catalogue       : {etat_apres['versions']}")
    if etat_apres["version"] != REVISION:
        problemes.append("l'upgrade final n'a pas atteint la révision attendue")
    if etat_apres["ecarts"] != etat_avant["ecarts"]:
        problemes.append(
            f"des lignes ont été perdues pendant le cycle "
            f"({etat_avant['ecarts']} → {etat_apres['ecarts']})"
        )
    # Les trois tables de la veille sont **créées** par cette migration :
    # un retour arrière les supprime, donc leur contenu part avec elles.
    # C'est le comportement attendu d'un downgrade, pas une perte
    # inopinée : ce qui doit survivre au cycle, ce sont les données
    # **antérieures** à la migration (les écarts), vérifié ci-dessus.
    print()
    print(
        "Note : les tables de veille sont créées par cette migration. Le downgrade les\n"
        f"supprime, donc leur contenu ({etat_avant['versions']} version(s) de catalogue,\n"
        f"{etat_avant['propositions']} proposition(s), {etat_avant['recherches']} recherche(s))\n"
        "part avec elles. Les données antérieures à la migration (les écarts) sont\n"
        "conservées : c'est ce que le cycle vérifie."
    )
    if etat_apres["versions"] != 0:
        problemes.append(
            "les tables de veille recréées par l'upgrade ne sont pas vides : "
            "la migration doit créer un schéma, pas des données"
        )

    print()
    if problemes:
        for probleme in problemes:
            print(f"PROBLEME : {probleme}")
        return 1
    print("OK : migration T8 appliquée, cloisonnée, cohérente et réversible.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
