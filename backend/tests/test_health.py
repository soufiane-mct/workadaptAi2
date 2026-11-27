"""Sonde de santé et route de version."""

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health_repond_avec_la_base_connectee() -> None:
    response = client.get("/health")

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["database"] == "up"


def test_ping_version_v1() -> None:
    response = client.get("/api/v1/ping")

    assert response.status_code == 200
    assert response.json()["service"] == "workadapt-api"
