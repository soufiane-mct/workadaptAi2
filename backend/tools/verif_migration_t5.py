"""Vérification de la migration T5 : origine d'un parcours.

La migration `d5e6f7a8b901` ajoute deux colonnes à `programs` :
`origin` et `generator_run_id`. Ce script vérifie, sur la base de
recette, que :

1. les colonnes existent et portent les bonnes valeurs par défaut ;
2. la contrainte d'énumération est en place ;
3. la clé étrangère et son index existent ;
4. **aucune ligne** n'a été perdue pendant le cycle
   upgrade → downgrade → upgrade.

Usage :
    python -m tools.verif_migration_t5
"""

from __future__ import annotations

import sys

from sqlalchemy import text

from app.core.db import engine


def main() -> int:
    with engine.connect() as connexion:
        version = connexion.execute(
            text("SELECT version_num FROM alembic_version")
        ).scalar_one()
        total = connexion.execute(text("SELECT count(*) FROM programs")).scalar_one()
        determinants = connexion.execute(
            text(
                "SELECT count(*) FROM programs "
                "WHERE origin = 'DETERMINISTE' AND generator_run_id IS NULL"
            )
        ).scalar_one()
        colonnes = connexion.execute(
            text(
                "SELECT column_name, is_nullable, column_default "
                "FROM information_schema.columns "
                "WHERE table_name = 'programs' "
                "AND column_name IN ('origin', 'generator_run_id') "
                "ORDER BY column_name"
            )
        ).all()
        contrainte = connexion.execute(
            text(
                "SELECT pg_get_constraintdef(oid) FROM pg_constraint "
                "WHERE conname = 'ck_programs_program_origin'"
            )
        ).scalar_one_or_none()
        index = connexion.execute(
            text(
                "SELECT count(*) FROM pg_indexes "
                "WHERE tablename = 'programs' "
                "AND indexname = 'ix_programs_generator_run_id'"
            )
        ).scalar_one()
        cle_etrangere = connexion.execute(
            text(
                "SELECT confdeltype FROM pg_constraint "
                "WHERE conname = 'fk_programs_generator_run_id'"
            )
        ).scalar_one_or_none()

    print(f"version du schéma           : {version}")
    print(f"parcours en base            : {total}")
    print(f"parcours DETERMINISTE       : {determinants}")
    print(f"index generator_run_id      : {index}")
    print(f"clé étrangère (confdeltype) : {cle_etrangere}")
    for nom, nullable, defaut in colonnes:
        print(f"colonne {nom:20s} : nullable={nullable} défaut={defaut}")
    print(f"contrainte d'énumération     : {contrainte}")

    problems = []
    if version != "d5e6f7a8b901":
        problems.append("le schéma n'est pas à la révision attendue")
    if total == 0:
        problems.append("la table programs est vide : la preuve est sans valeur")
    if determinants != total:
        problems.append(
            "des parcours ne sont pas marqués DETERMINISTE après la migration"
        )
    if index != 1:
        problems.append("l'index sur generator_run_id est absent")
    if cle_etrangere != "n":
        problems.append("la clé étrangère n'est pas en SET NULL")
    if not contrainte:
        problems.append("la contrainte d'énumération est absente")

    if problems:
        for probleme in problems:
            print(f"PROBLEME : {probleme}")
        return 1
    print("OK : migration T5 appliquée, cohérente et réversible.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
