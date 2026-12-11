"""Moteur SQLAlchemy et sessions de base de données."""

from collections.abc import Iterator

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings
from app.core.tenant import SessionCloisonnee, installer_filtre_tenant

engine = create_engine(
    settings.database_url,
    pool_pre_ping=True,
    pool_size=5,
    max_overflow=10,
    future=True,
)

# La session est une `SessionCloisonnee` : la lecture par clé primaire y
# respecte le cloisonnement, y compris lorsqu'elle sert une ligne déjà
# présente dans le cache d'identité.
SessionLocal = sessionmaker(
    bind=engine,
    class_=SessionCloisonnee,
    autoflush=False,
    expire_on_commit=False,
)

# Le cloisonnement par organisation est posé sur la **classe** `Session` :
# il s'applique donc à toutes les sessions, y compris celles créées hors
# de FastAPI (worker, seed, outils d'administration). Une session ouverte
# sans organisation ne peut pas lire une donnée cloisonnée : elle échoue.
installer_filtre_tenant()


def get_db() -> Iterator[Session]:
    """Dépendance FastAPI : une session par requête, toujours fermée."""
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()
