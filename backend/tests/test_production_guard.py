"""Garde de démarrage : ce qu'un déploiement en production ne peut pas ignorer.

Le service refuse de démarrer si la configuration est dangereuse. Ces tests
vérifient **ce refus**, pas seulement le code qui l'exprime : une garde qui
ne refuse pas ne protège rien.
"""

from __future__ import annotations

import pytest

from app.core.config import Settings
from app.core.production_guard import (
    ConfigurationInvalide,
    analyser,
    verifier,
)


def configuration_production(**surcharges: object) -> Settings:
    """Configuration de production valide, surchargeable."""
    valeurs: dict[str, object] = {
        "app_env": "production",
        "jwt_secret": "un-secret-de-signature-suffisamment-long-2026",
        "auth_mode": "cookie",
        "groq_api_key": "gsk_exemple_de_cle",
        "cors_origins": "https://workadapt.exemple.fr",
        "seed_password": "MotDePasseInitial2026!",
    }
    valeurs.update(surcharges)
    return Settings(**valeurs)


def test_developpement_ne_bloque_rien() -> None:
    verdict = analyser(Settings(app_env="development"))

    assert verdict.anomalies == []
    assert verdict.bloquant is False


def test_production_valide_ne_signale_aucune_anomalie() -> None:
    verdict = analyser(configuration_production())

    assert verdict.anomalies == []
    assert verdict.bloquant is False


def test_secret_de_developpement_refuse() -> None:
    verdict = analyser(
        configuration_production(jwt_secret="dev-only-secret-workadapt-local-2026-change-me")
    )

    assert any("développement" in anomalie for anomalie in verdict.anomalies)


def test_secret_absent_refuse() -> None:
    verdict = analyser(configuration_production(jwt_secret=""))

    assert any("absent" in anomalie for anomalie in verdict.anomalies)


def test_secret_trop_court_refuse() -> None:
    verdict = analyser(configuration_production(jwt_secret="court"))

    assert any("trop court" in anomalie for anomalie in verdict.anomalies)


def test_session_en_jetons_refusee_en_production() -> None:
    verdict = analyser(configuration_production(auth_mode="bearer"))

    assert any("httpOnly" in anomalie for anomalie in verdict.anomalies)


def test_cle_fournisseur_absente_refusee() -> None:
    verdict = analyser(configuration_production(groq_api_key=""))

    assert any("GROQ_API_KEY" in anomalie for anomalie in verdict.anomalies)


def test_origine_locale_refusee_en_production() -> None:
    verdict = analyser(configuration_production(cors_origins="http://localhost:4200"))

    assert any("CORS_ORIGINS" in anomalie for anomalie in verdict.anomalies)


def test_absence_dorigine_refusee() -> None:
    verdict = analyser(configuration_production(cors_origins=""))

    assert any("CORS_ORIGINS" in anomalie for anomalie in verdict.anomalies)


def test_mot_de_passe_du_seed_refuse() -> None:
    verdict = analyser(configuration_production(seed_password="Demo2026!"))

    assert any("SEED_PASSWORD" in anomalie for anomalie in verdict.anomalies)


def test_zdr_non_prouvee_est_un_avertissement_pas_un_blocage() -> None:
    """Sans ZDR, les agents ne travaillent que sur des données synthétiques.

    Le service doit **pouvoir** démarrer : c'est en le faisant tourner que
    l'exploitant termine la mise en conformité.
    """
    verdict = analyser(configuration_production(llm_allow_real_data=False))

    assert verdict.anomalies == []
    assert any("rétention zéro" in avertissement for avertissement in verdict.avertissements)


def test_verifier_leve_une_exception_qui_renseigne_toutes_les_anomalies() -> None:
    configuration = configuration_production(
        jwt_secret="dev-only-secret-workadapt-local-2026-change-me",
        groq_api_key="",
        auth_mode="bearer",
    )

    with pytest.raises(ConfigurationInvalide) as erreur:
        verifier(configuration)

    anomalie = erreur.value
    assert len(anomalie.anomalies) >= 3
    assert "GROQ_API_KEY" in str(anomalie)


def test_verifier_accepte_une_configuration_valide() -> None:
    verdict = verifier(configuration_production())

    assert verdict.bloquant is False
