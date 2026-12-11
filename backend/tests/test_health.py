"""Sonde de santé et route de version.

Ces tests couvrent deux choses :

1. la sonde décrit l'**état réel** du service (base, file de travail,
   socle LLM) sans jamais exposer de secret ;
2. la sonde **ne fuit aucune connexion**. C'est un point critique : une
   connexion laissée « idle in transaction » retient des verrous sur la
   base et bloque le vidage des tables entre deux tests — la suite
   entière se fige alors sans message d'erreur.
"""

from fastapi.testclient import TestClient
from sqlalchemy import text

from app.main import app

client = TestClient(app)


def _sessions_en_transaction_ouverte(session) -> int:
    """Nombre de sessions PostgreSQL « idle in transaction » sur la base.

    La session du test elle-même est comptée : c'est pourquoi le test
    compare un **écart** avant/après, et non une valeur absolue.
    """
    return int(
        session.execute(
            text(
                """
                select count(*)
                from pg_stat_activity
                where datname = current_database()
                  and state = 'idle in transaction'
                """
            )
        ).scalar_one()
    )


def test_health_repond_avec_la_base_connectee() -> None:
    response = client.get("/health")

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["database"] == "up"


def test_health_decrit_la_file_de_travail_et_le_socle_llm() -> None:
    """La sonde annonce la file et le socle LLM, sans secret."""
    response = client.get("/health")

    assert response.status_code == 200
    payload = response.json()

    assert "jobs_en_attente" in payload["worker"]
    assert payload["llm"]["fournisseur"] == "groq"
    # Le quota est décrit par des compteurs et des plafonds.
    assert "plafond_requetes" in payload["llm"]["quota"]

    # Aucun secret ne figure dans la sonde.
    corps = response.text
    assert "gsk_" not in corps
    assert "GROQ_API_KEY" not in corps


def test_health_ne_laisse_aucune_connexion_ouverte(session) -> None:
    """La sonde rend sa connexion : aucune transaction ne reste ouverte.

    Régression : la sonde utilisait sa session **après** la sortie du
    bloc `with`. SQLAlchemy rouvrait alors une nouvelle connexion, dont
    la transaction ne serait jamais terminée. La connexion restait
    « idle in transaction » et bloquait le `TRUNCATE` des tests suivants.
    """
    avant = _sessions_en_transaction_ouverte(session)

    for _ in range(3):
        assert client.get("/health").status_code == 200

    apres = _sessions_en_transaction_ouverte(session)

    assert apres <= avant, (
        "la sonde de santé laisse une connexion en transaction ouverte "
        f"({avant} -> {apres})"
    )


def test_ping_version_v1() -> None:
    response = client.get("/api/v1/ping")

    assert response.status_code == 200
    assert response.json()["service"] == "workadapt-api"
