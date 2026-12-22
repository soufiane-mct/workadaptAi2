"""Fixtures pytest : base de test dédiée, migrations appliquées, tables vides."""

import os
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest
from sqlalchemy import create_engine, select, text
from sqlalchemy.engine import make_url

BACKEND_ROOT = Path(__file__).resolve().parents[1]
TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+psycopg://workadapt:workadapt_dev@localhost:5433/workadapt_test",
)

# L'URL de test doit primer sur le `.env` de développement : on la positionne
# avant l'import de l'application.
os.environ["DATABASE_URL"] = TEST_DATABASE_URL
os.environ["TEST_DATABASE_URL"] = TEST_DATABASE_URL

# La base de test est **synthétique par construction** : elle ne contient que
# des données inventées. L'organisation de test est donc déclarée synthétique,
# ce qui autorise le chemin « charge utile synthétique » de l'agent analyste.
# Sans cela, ce chemin serait fermé — et c'est exactement ce que l'on veut
# ailleurs.
#
# La variable doit être positionnée **avant** l'import de l'application : la
# configuration est lue une seule fois, au premier import. La valeur est
# vérifiée plus bas, contre la constante du code.
os.environ.setdefault("LLM_SYNTHETIC_ORGANIZATION_SLUGS", "default")

# La suite reste fail-closed par défaut, indépendamment du `.env` local : les
# tests qui vérifient le chemin « données réelles » lèvent explicitement le
# drapeau via `monkeypatch.setattr(settings, "llm_allow_real_data", True)`.
os.environ["LLM_ALLOW_REAL_DATA"] = "false"

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402

from app.core.db import SessionLocal  # noqa: E402
from app.core.db import engine as db_engine  # noqa: E402
from app.core.tenant import (  # noqa: E402
    NOM_ORGANISATION_DEFAUT,
    ORGANISATION_DEFAUT,
    SLUG_ORGANISATION_DEFAUT,
    poser_organization,
)
from app.models import (  # noqa: E402
    Base,
    Organization,
    User,
)
from app.models.enums import RoleSource  # noqa: E402

# La valeur déclarée doit correspondre à la constante du code : une
# organisation de test renommée ne doit pas laisser le chemin synthétique
# ouvert sur une autre organisation, ni fermé sur la bonne.
assert SLUG_ORGANISATION_DEFAUT == "default", (
    "le slug de l'organisation de test a changé : la déclaration synthétique doit être mise à jour"
)


def _ensure_database() -> None:
    url = make_url(TEST_DATABASE_URL)
    admin_engine = create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin_engine.connect() as connection:
        exists = connection.execute(
            text("SELECT 1 FROM pg_database WHERE datname = :name"),
            {"name": url.database},
        ).scalar()
        if not exists:
            connection.execute(text(f'CREATE DATABASE "{url.database}"'))
    admin_engine.dispose()


@pytest.fixture(scope="session", autouse=True)
def migrated_database() -> Iterator[None]:
    """Crée la base de test si besoin et applique toutes les migrations."""
    _ensure_database()
    config = Config(str(BACKEND_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_ROOT / "migrations"))
    config.set_main_option("sqlalchemy.url", TEST_DATABASE_URL)
    command.upgrade(config, "head")
    yield


@pytest.fixture(autouse=True)
def clean_tables() -> Iterator[None]:
    """Vide les tables entre deux tests, sans toucher au schéma.

    Toutes les tables sont purgées, y compris `organizations` : une
    entreprise créée par un test ne doit pas survivre au test suivant,
    sous peine de heurter l'unicité du `slug`. L'organisation de
    l'installation est recréée aussitôt, avec son identifiant **fixe** :
    le périmètre de la suite est donc toujours le même.
    """
    with db_engine.begin() as connection:
        # `TRUNCATE ... CASCADE` n'a pas besoin d'un ordre de dépendance et
        # `sorted_tables` avertit sur les cycles de clés étrangères du schéma.
        tables = ", ".join(f'"{table.name}"' for table in Base.metadata.tables.values())
        # Un délai d'attente de verrou évite que la suite **se fige
        # silencieusement** si une connexion a laissé une transaction
        # ouverte : l'attente finit par échouer avec un message
        # explicite, au lieu de bloquer indéfiniment sans trace.
        connection.execute(text("SET LOCAL lock_timeout = '15s'"))
        connection.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))

    # L'organisation de l'installation est rétablie : c'est elle qui porte
    # le périmètre de toutes les données créées par la suite.
    with SessionLocal() as setup:
        setup.add(
            Organization(
                id=ORGANISATION_DEFAUT,
                slug=SLUG_ORGANISATION_DEFAUT,
                name=NOM_ORGANISATION_DEFAUT,
            )
        )
        setup.commit()

    # Le périmètre est établi avant tout accès aux données : une donnée
    # cloisonnée ne peut pas être lue sans organisation déclarée.
    poser_organization(ORGANISATION_DEFAUT)

    # Le catalogue des outils est **versionné en base**, mais le processus
    # en garde une copie en mémoire : elle doit repartir de la version
    # embarquée, comme la base qui vient d'être vidée.
    from app.services import catalogue

    catalogue.reinitialiser()

    yield


@pytest.fixture
def engine():
    """Moteur SQLAlchemy branché sur la base de test."""
    return db_engine


@pytest.fixture
def session():
    """Session SQLAlchemy liée à la base de test."""
    with SessionLocal() as db_session:
        yield db_session


def valider_compte(session, email: str) -> None:
    """Valide un compte inscrit : son rôle demandé devient utilisable.

    Les tests qui portent sur un espace métier utilisent ce raccourci : ils
    s'intéressent à la règle testée, pas à l'approbation administrative.
    """
    compte = session.scalar(select(User).where(User.email == email))
    assert compte is not None, f"compte inconnu : {email}"
    compte.role_source = RoleSource.ADMIN
    compte.role_validated_at = datetime.now(UTC)
    session.commit()


@pytest.fixture
def valider(session):
    """Raccourci de validation d'un compte inscrit."""
    return lambda email: valider_compte(session, email)
