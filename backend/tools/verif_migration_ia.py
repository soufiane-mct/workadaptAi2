"""Vérifie l'état de la migration du consentement IA sur une base donnée.

Le script est **tolérant** : après un retour arrière, la colonne
`ai_transfer` n'existe plus. Le script doit alors le dire, et non échouer.

Usage :
    python -m tools.verif_migration_ia <url_base>
"""

from __future__ import annotations

import sys

from sqlalchemy import create_engine, text

url = sys.argv[1]
moteur = create_engine(url)
with moteur.connect() as connexion:
    version = connexion.execute(text("select version_num from alembic_version")).fetchall()
    colonnes = connexion.execute(
        text(
            "select table_name, column_name, is_nullable, column_default "
            "from information_schema.columns "
            "where column_name = 'ai_transfer' order by table_name"
        )
    ).fetchall()
    if colonnes:
        lignes = connexion.execute(
            text(
                "select 'consents' as table, count(*) as total, "
                "count(*) filter (where ai_transfer) as accords "
                "from consents "
                "union all select 'consent_events', count(*), "
                "count(*) filter (where ai_transfer) from consent_events"
            )
        ).fetchall()
    else:
        lignes = []
print("version :", version)
print("colonnes :", colonnes)
print("lignes (table, total, accords) :", lignes)
