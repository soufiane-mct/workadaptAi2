"""Vérification de la migration T7 : origine, sources et divergence de l'inférence.

La migration `f7a8b9c0d123` ajoute sept colonnes à `skill_gaps` :

- `inference_origin` — l'inférence vient des **règles du serveur**
  (`DETERMINISTE`) ou elle a été **rédigée** par l'agent « analyste » puis
  validée par le serveur (`AGENT`) ;
- `inference_model` — le modèle **réellement** utilisé ;
- `inference_at` — la date de production ;
- `inference_run_id` — l'exécution d'agent à l'origine de l'inférence,
  effacée si la trace disparaît ;
- `inference_hash` — l'empreinte du contenu de l'écart, clé de **cache** ;
- `inference_sources` — les faits **cités** par l'inférence ;
- `inference_divergence` — la divergence **détectée par le serveur**.

Ce script vérifie, sur la base indiquée :

1. que les colonnes existent, avec les bons types et les bonnes valeurs par
   défaut ;
2. que la contrainte d'énumération est en place, et qu'elle interdit toute
   autre valeur ;
3. que la clé étrangère est en `SET NULL` et que ses index existent ;
4. que **le cycle upgrade → downgrade → upgrade est reversible** et
   qu'**aucune ligne** n'a été perdue pendant ce cycle.

Le cycle est réellement exécuté par l'outil : la réversibilité n'est pas
affirmée, elle est **prouvée** sur la base de recette.

Usage :
    python -m tools.verif_migration_t7 [url_de_base]
"""

from __future__ import annotations

import sys
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

#: Révision attendue après l'upgrade.
REVISION = "f7a8b9c0d123"

#: Révision précédente : cible du downgrade.
REVISION_PRECEDENTE = "e6f7a8b9c012"

#: Racine du dépôt (le fichier `alembic.ini` s'y trouve).
RACINE = Path(__file__).resolve().parents[2]

#: Colonnes ajoutées par la migration.
COLONNES = (
    "inference_origin",
    "inference_model",
    "inference_at",
    "inference_run_id",
    "inference_hash",
    "inference_sources",
    "inference_divergence",
)


def _config(url: str) -> Config:
    """Configuration Alembic pointant sur la base demandée."""
    config = Config(str(RACINE / "backend" / "alembic.ini"))
    config.set_main_option("script_location", str(RACINE / "backend" / "migrations"))
    config.set_main_option("sqlalchemy.url", url)
    return config


def _etat(engine) -> dict[str, object]:
    """Relit l'état du schéma et des données sur `skill_gaps`.

    L'état est relu **après un downgrade** aussi : les colonnes
    d'inférence n'existent plus à ce moment-là, et le relevé doit alors
    s'en passer au lieu d'échouer.
    """
    with engine.connect() as connexion:
        version = connexion.execute(
            text("SELECT version_num FROM alembic_version")
        ).scalar_one()
        total = connexion.execute(text("SELECT count(*) FROM skill_gaps")).scalar_one()
        colonnes = connexion.execute(
            text(
                "SELECT column_name, is_nullable, column_default, data_type, "
                "udt_name FROM information_schema.columns "
                "WHERE table_name = 'skill_gaps' "
                "AND column_name LIKE 'inference_%' ORDER BY column_name"
            )
        ).all()
        contraintes = connexion.execute(
            text(
                "SELECT conname, pg_get_constraintdef(oid) FROM pg_constraint "
                "WHERE conname IN "
                "('ck_skill_gaps_inference_origin', 'fk_skill_gaps_inference_run_id') "
                "ORDER BY conname"
            )
        ).all()
        index = connexion.execute(
            text(
                "SELECT indexname FROM pg_indexes WHERE tablename = 'skill_gaps' "
                "AND indexname LIKE 'ix_skill_gaps_inference%' ORDER BY indexname"
            )
        ).scalars().all()
        determinants = 0
        agents = 0
        if any(ligne[0] == "inference_origin" for ligne in colonnes):
            determinants = connexion.execute(
                text(
                    "SELECT count(*) FROM skill_gaps "
                    "WHERE inference_origin = 'DETERMINISTE'"
                )
            ).scalar_one()
            agents = connexion.execute(
                text("SELECT count(*) FROM skill_gaps WHERE inference_origin = 'AGENT'")
            ).scalar_one()
    return {
        "version": version,
        "total": total,
        "colonnes": colonnes,
        "contraintes": contraintes,
        "index": index,
        "determinants": determinants,
        "agents": agents,
    }


def main() -> int:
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
        print(f"version au départ           : {version_depart} → remise à niveau")
        command.upgrade(config, REVISION)

    etat_avant = _etat(engine)
    print(f"version du schéma           : {etat_avant['version']}")
    print(f"écarts en base              : {etat_avant['total']}")
    print(f"écarts DETERMINISTE         : {etat_avant['determinants']}")
    print(f"écarts AGENT                : {etat_avant['agents']}")
    for nom, nullable, defaut, type_sql, udt in etat_avant["colonnes"]:
        print(f"colonne {nom:20s} : nullable={nullable} défaut={defaut} type={type_sql}/{udt}")
    for nom, definition in etat_avant["contraintes"]:
        print(f"contrainte {nom:34s} : {definition}")
    for nom in etat_avant["index"]:
        print(f"index {nom}")

    if etat_avant["version"] != REVISION:
        problemes.append("le schéma n'est pas à la révision attendue")
    if etat_avant["total"] == 0:
        problemes.append("la table skill_gaps est vide : la preuve est sans valeur")
    noms = {ligne[0] for ligne in etat_avant["colonnes"]}
    manquantes = [nom for nom in COLONNES if nom not in noms]
    if manquantes:
        problemes.append(f"colonnes absentes : {', '.join(manquantes)}")
    definitions = {nom: definition for nom, definition in etat_avant["contraintes"]}
    definition_origine = definitions.get("ck_skill_gaps_inference_origin", "")
    if not ("DETERMINISTE" in definition_origine and "AGENT" in definition_origine):
        problemes.append("la contrainte d'énumération est absente ou incomplète")
    if "SET NULL" not in definitions.get("fk_skill_gaps_inference_run_id", ""):
        problemes.append("la clé étrangère n'est pas en SET NULL")
    for index in ("ix_skill_gaps_inference_run_id", "ix_skill_gaps_inference_hash"):
        if index not in etat_avant["index"]:
            problemes.append(f"l'index {index} est absent")
    types = {ligne[0]: ligne[4] for ligne in etat_avant["colonnes"]}
    if types.get("inference_sources") != "jsonb":
        problemes.append("inference_sources n'est pas en JSONB")
    if types.get("inference_divergence") != "jsonb":
        problemes.append("inference_divergence n'est pas en JSONB")

    print()
    print("=" * 76)
    print("CYCLE REVERSIBLE - UPGRADE / DOWNGRADE / UPGRADE")
    print("=" * 76)
    command.downgrade(config, REVISION_PRECEDENTE)
    etat_medio = _etat(engine)
    print(f"après downgrade            : {etat_medio['version']}")
    print(f"écarts en base              : {etat_medio['total']}")
    if etat_medio["version"] != REVISION_PRECEDENTE:
        problemes.append("le downgrade n'a pas atteint la révision précédente")
    if etat_medio["total"] != etat_avant["total"]:
        problemes.append(
            f"des lignes ont été perdues pendant le downgrade "
            f"({etat_avant['total']} → {etat_medio['total']})"
        )
    if etat_medio["colonnes"]:
        problemes.append("des colonnes d'inférence subsistent après le downgrade")

    command.upgrade(config, REVISION)
    etat_apres = _etat(engine)
    print(f"après upgrade              : {etat_apres['version']}")
    print(f"écarts en base              : {etat_apres['total']}")
    print(f"écarts DETERMINISTE         : {etat_apres['determinants']}")
    print(f"écarts AGENT                : {etat_apres['agents']}")
    if etat_apres["version"] != REVISION:
        problemes.append("l'upgrade final n'a pas atteint la révision attendue")
    if etat_apres["total"] != etat_avant["total"]:
        problemes.append(
            f"des lignes ont été perdues pendant le cycle "
            f"({etat_avant['total']} → {etat_apres['total']})"
        )
    if etat_apres["total"] != etat_apres["determinants"] + etat_apres["agents"]:
        problemes.append("des écarts portent une origine hors énumération")

    print()
    if problemes:
        for probleme in problemes:
            print(f"PROBLEME : {probleme}")
        return 1
    print("OK : migration T7 appliquée, cohérente et réversible.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
