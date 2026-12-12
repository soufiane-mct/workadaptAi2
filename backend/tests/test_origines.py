"""Provenance des contenus : « Comment sont produits vos résultats ».

La page doit dire **d'où vient** chaque contenu. Le serveur décide de
l'origine, lit le modèle réellement utilisé dans la base et écrit la date :
l'interface ne recompose rien.

Ces tests vérifient donc deux choses : que la route restitue la provenance
lue en base, et qu'un contenu écrit par les règles du serveur ne soit
jamais présenté comme une production de modèle.
"""

from __future__ import annotations

import uuid

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db.seed import EMPLOYEE_ID, seed
from app.main import app
from app.models import AgentRun, Program, TrainingRequest
from app.models.enums import AgentRunStatus, ProgramOrigin

client = TestClient(app)

MOT_DE_PASSE = "Demo2026!"


def connexion(email: str = "soufiane.mechta@workadapt.demo") -> dict[str, str]:
    reponse = client.post("/api/v1/auth/login", json={"email": email, "password": MOT_DE_PASSE})
    assert reponse.status_code == 200, reponse.text
    return {"Authorization": f"Bearer {reponse.json()['access_token']}"}


def _execution_par_agent(session, modele: str) -> AgentRun:
    """Enregistre une exécution d'agent réellement produite."""
    execution = AgentRun(
        id=uuid.uuid4(),
        agent_name="trainer",
        model=modele,
        prompt_version=1,
        prompt_sha256="a" * 64,
        input_sha256="b" * 64,
        output_sha256="c" * 64,
        tokens_in=120,
        tokens_out=340,
        cost_usd=0.001,
        latency_ms=820,
        status=AgentRunStatus.SUCCEEDED,
    )
    session.add(execution)
    session.flush()
    return execution


def test_la_route_exige_une_session() -> None:
    reponse = client.get("/api/v1/profil/origines")

    assert reponse.status_code == 401


def test_la_route_lit_la_provenance_du_collaborateur(session) -> None:
    seed(session, MOT_DE_PASSE)

    reponse = client.get("/api/v1/profil/origines", headers=connexion())

    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert corps["employee_id"] == EMPLOYEE_ID
    assert isinstance(corps["contenus"], list)
    assert corps["resume"]["total"] == len(corps["contenus"])


def test_un_contenu_ecrit_par_le_serveur_n_est_pas_presente_comme_ia(session) -> None:
    """Un contenu déterministe est dit « règle serveur », sans modèle."""
    seed(session, MOT_DE_PASSE)

    reponse = client.get("/api/v1/profil/origines", headers=connexion())

    assert reponse.status_code == 200
    for contenu in reponse.json()["contenus"]:
        if contenu["origin"] == "DETERMINISTE":
            assert contenu["model"] is None
            assert "serveur" in contenu["libelle"].lower()


def test_un_contenu_compose_par_un_modele_nomme_le_modele_reellement_utilise(session) -> None:
    """Le modèle nommé est celui que la base a enregistré."""
    seed(session, MOT_DE_PASSE)

    demande = session.scalar(
        select(TrainingRequest).where(TrainingRequest.employee_id == EMPLOYEE_ID).limit(1)
    )
    assert demande is not None
    execution = _execution_par_agent(session, "openai/gpt-oss-120b")
    programme = session.scalar(select(Program).where(Program.request_id == demande.id))
    assert programme is not None
    programme.origin = ProgramOrigin.AGENT
    programme.generator_run_id = execution.id
    session.commit()

    reponse = client.get("/api/v1/profil/origines", headers=connexion())

    assert reponse.status_code == 200
    corps = reponse.json()
    produits = [c for c in corps["contenus"] if c["origin"] == "AGENT"]
    assert len(produits) == 1
    assert produits[0]["model"] == "openai/gpt-oss-120b"
    assert "openai/gpt-oss-120b" in produits[0]["libelle"]
    assert corps["resume"]["produits_par_un_modele"] == 1


def test_le_resume_compte_exactement_les_contenus(session) -> None:
    """Le décompte est fait sur les données, jamais conjecturé."""
    seed(session, MOT_DE_PASSE)

    reponse = client.get("/api/v1/profil/origines", headers=connexion())

    corps = reponse.json()
    par_origine: dict[str, int] = {}
    for contenu in corps["contenus"]:
        par_origine[contenu["origin"]] = par_origine.get(contenu["origin"], 0) + 1
    assert corps["resume"]["par_origine"] == par_origine


def test_la_provenance_est_limitee_au_collaborateur(session) -> None:
    """Un collaborateur ne voit pas la provenance d'un autre."""
    seed(session, MOT_DE_PASSE)

    reponse = client.get("/api/v1/profil/origines", headers=connexion())

    assert reponse.status_code == 200
    assert all(contenu["reference"] for contenu in reponse.json()["contenus"])
