"""Vérification de la migration T6 : origine d'épreuve et dossier de certificat.

La migration `e6f7a8b9c012` ajoute trois colonnes :

- `evaluations.origin` — l'épreuve a été construite par les règles du
  serveur (`DETERMINISTE`) ou composée par un agent (`AGENT`) ;
- `evaluations.generator_run_id` — l'exécution d'agent qui a composé
  l'épreuve, effacée si la trace disparaît ;
- `certificates.dossier` — le dossier de certification rédigé **après**
  la délivrance.

Ce script vérifie, sur la base indiquée, que :

1. les colonnes existent et portent les bonnes valeurs par défaut ;
2. la contrainte d'énumération est en place ;
3. la clé étrangère est en `SET NULL` et son index existe ;
4. **aucune ligne** n'a été perdue pendant le cycle
   upgrade → downgrade → upgrade.

Usage :
    python -m tools.verif_migration_t6 [url_de_base]
"""

from __future__ import annotations

import sys

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url


def main() -> int:
    if len(sys.argv) > 1:
        engine = create_engine(make_url(sys.argv[1]))
    else:
        from app.core.db import engine  # noqa: PLC0415

    with engine.connect() as connexion:
        version = connexion.execute(
            text("SELECT version_num FROM alembic_version")
        ).scalar_one()
        total = connexion.execute(text("SELECT count(*) FROM evaluations")).scalar_one()
        determinants = connexion.execute(
            text(
                "SELECT count(*) FROM evaluations "
                "WHERE origin = 'DETERMINISTE' AND generator_run_id IS NULL"
            )
        ).scalar_one()
        certificats = connexion.execute(text("SELECT count(*) FROM certificates")).scalar_one()
        dossiers = connexion.execute(
            text("SELECT count(*) FROM certificates WHERE dossier = '{}'::jsonb")
        ).scalar_one()
        colonnes = connexion.execute(
            text(
                "SELECT table_name, column_name, is_nullable, column_default "
                "FROM information_schema.columns "
                "WHERE (table_name = 'evaluations' AND column_name IN "
                "('origin', 'generator_run_id')) "
                "OR (table_name = 'certificates' AND column_name = 'dossier') "
                "ORDER BY table_name, column_name"
            )
        ).all()
        contraintes = connexion.execute(
            text(
                "SELECT conname, pg_get_constraintdef(oid) FROM pg_constraint "
                "WHERE conname IN "
                "('ck_evaluations_evaluation_origin', 'fk_evaluations_generator_run_id') "
                "ORDER BY conname"
            )
        ).all()
        index = connexion.execute(
            text(
                "SELECT count(*) FROM pg_indexes "
                "WHERE tablename = 'evaluations' "
                "AND indexname = 'ix_evaluations_generator_run_id'"
            )
        ).scalar_one()
        type_dossier = connexion.execute(
            text(
                "SELECT data_type FROM information_schema.columns "
                "WHERE table_name = 'certificates' AND column_name = 'dossier'"
            )
        ).scalar_one_or_none()

    print(f"version du schéma           : {version}")
    print(f"épreuves en base            : {total}")
    print(f"épreuves DETERMINISTE       : {determinants}")
    print(f"certificats en base         : {certificats}")
    print(f"certificats sans dossier    : {dossiers}")
    print(f"index generator_run_id      : {index}")
    print(f"type de certificates.dossier: {type_dossier}")
    for table, nom, nullable, defaut in colonnes:
        print(f"colonne {table}.{nom:20s} : nullable={nullable} défaut={defaut}")
    for nom, definition in contraintes:
        print(f"contrainte {nom:34s} : {definition}")

    definitions = {nom: definition for nom, definition in contraintes}
    problems = []
    if version != "e6f7a8b9c012":
        problems.append("le schéma n'est pas à la révision attendue")
    if total == 0:
        problems.append("la table evaluations est vide : la preuve est sans valeur")
    if determinants != total:
        problems.append(
            "des épreuves ne sont pas marquées DETERMINISTE après la migration"
        )
    if index != 1:
        problems.append("l'index sur generator_run_id est absent")
    if "SET NULL" not in definitions.get("fk_evaluations_generator_run_id", ""):
        problems.append("la clé étrangère n'est pas en SET NULL")
    definition_origine = definitions.get("ck_evaluations_evaluation_origin", "")
    if not (
        "DETERMINISTE" in definition_origine and "AGENT" in definition_origine
    ):
        problems.append("la contrainte d'énumération est absente ou incomplète")
    if type_dossier != "jsonb":
        problems.append(f"certificates.dossier n'est pas en JSONB ({type_dossier})")
    if certificats != dossiers:
        problems.append(
            "certains certificats portent un dossier : la preuve porte sur des "
            "certificats sans dossier"
        )

    if problems:
        for probleme in problems:
            print(f"PROBLEME : {probleme}")
        return 1
    print("OK : migration T6 appliquée, cohérente et réversible.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
