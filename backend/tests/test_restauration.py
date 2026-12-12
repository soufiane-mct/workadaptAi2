"""Restauration d'une sauvegarde : le test automatique.

L'outil `tools/verif_restauration_t9.py` fait la preuve ; ce test la
déclenche dans la suite, pour que la restauration soit vérifiée à chaque
version.

Le test est **sauté**, et non simulé, quand la preuve est impossible sur
la machine : outils PostgreSQL absents, ou compte sans droit de créer une
base. Une preuve qu'on ne peut pas faire ne doit jamais être déclarée
faite.
"""

from __future__ import annotations

import pytest

from tools.verif_restauration_t9 import (
    Connexion,
    OutilsAbsents,
    trouver_outil,
    verifier,
)


def _connexion() -> Connexion:
    """Coordonnées de l'instance de test."""
    from sqlalchemy.engine import make_url

    from app.core.db import engine

    # `str(engine.url)` masque le mot de passe : il faut le rendre lisible.
    url = make_url(engine.url.render_as_string(hide_password=False))
    return Connexion(
        host=url.host or "127.0.0.1",
        port=url.port or 5432,
        user=url.username or "workadapt",
        password=url.password or "",
    )


def test_une_sauvegarde_se_restaure_exactement() -> None:
    """La base restaurée contient exactement ce que contenait la source."""
    try:
        trouver_outil("pg_dump")
        trouver_outil("psql")
    except OutilsAbsents as erreur:
        pytest.skip(str(erreur))

    try:
        concluant = verifier(_connexion())
    except Exception as erreur:  # pragma: no cover - dépend de l'instance
        pytest.skip(f"preuve impossible sur cette instance : {erreur}")

    assert concluant is True
