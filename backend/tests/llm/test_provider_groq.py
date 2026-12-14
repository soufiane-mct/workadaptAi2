"""Tests du fournisseur Groq — **sans aucun accès réseau**.

Chaque test double le transport HTTP : une réponse est fabriquée, jamais
demandée à Groq. Le but est de prouver le comportement du client dans les
situations qui comptent : succès, quota atteint, panne, délai dépassé,
modèle retiré, sortie illisible, circuit ouvert.
"""

from __future__ import annotations

import json

import httpx
import pytest

from app.services.llm.base import (
    CircuitOuvert,
    ErreurLLM,
    ModeleIndisponible,
    QuotaDepasse,
    RequeteLLM,
    SortieInvalide,
)
from app.services.llm.groq import CircuitBreaker, GroqFournisseur

BASE = "https://api.groq.test/openai/v1"


def _reponse(
    statut: int = 200,
    *,
    corps: dict | None = None,
    entetes: dict[str, str] | None = None,
) -> httpx.Response:
    """Réponse HTTP fabriquée, pour le double de transport."""
    if corps is None:
        corps = {
            "model": "openai/gpt-oss-120b",
            "choices": [
                {
                    "message": {
                        "content": (
                            '{"experiences": [], "certifications": [], "projects": [], "tools": []}'
                        )
                    },
                    "finish_reason": "stop",
                }
            ],
            "usage": {
                "prompt_tokens": 120,
                "completion_tokens": 40,
                "total_time": 0.25,
            },
        }
    return httpx.Response(
        status_code=statut,
        json=corps,
        headers=entetes or {},
        request=httpx.Request("POST", f"{BASE}/chat/completions"),
    )


def _fournisseur(
    gestionnaire: object,
    *,
    cle: str = "gsk_test",
    max_retries: int = 2,
) -> GroqFournisseur:
    """Fournisseur branché sur un transport doublé."""
    return GroqFournisseur(
        client=httpx.Client(transport=httpx.MockTransport(gestionnaire)),
        cle_api=cle,
        base_url=BASE,
        timeout_s=5.0,
        max_retries=max_retries,
        temporisation=lambda _: None,
    )


def _requete(**kwargs) -> RequeteLLM:
    """Requête minimale.

    Ces tests portent sur le **transport** : la charge utile est déclarée
    synthétique (`donnees_reelles=False`). Sans cette déclaration, le
    garde-fou de confidentialité refuserait l'appel avant même le réseau
    — c'est exactement son rôle, et il a ses propres tests plus bas.
    """
    base = {
        "modele": "openai/gpt-oss-120b",
        "messages": [{"role": "user", "content": "Analyse ce document."}],
        "agent": "lecture_document",
        "donnees_reelles": False,
    }
    base.update(kwargs)
    return RequeteLLM(**base)


# --------------------------------------------------------------------------
# Succès
# --------------------------------------------------------------------------


def test_un_appel_reussi_renvoie_tokens_cout_et_latence() -> None:
    """Un 200 produit une réponse mesurée, avec le coût calculé."""

    def gestionnaire(_requete: httpx.Request) -> httpx.Response:
        return _reponse(
            200,
            corps={
                "model": "openai/gpt-oss-120b",
                "choices": [
                    {
                        "message": {
                            "content": '{"experiences": [], "certifications": [], '
                            '"projects": [], "tools": []}'
                        },
                        "finish_reason": "stop",
                    }
                ],
                "usage": {
                    "prompt_tokens": 120,
                    "completion_tokens": 40,
                    "total_time": 0.25,
                },
            },
            entetes={
                "x-ratelimit-remaining-requests": "999",
                "x-ratelimit-remaining-tokens": "7905",
            },
        )

    fournisseur = _fournisseur(gestionnaire)
    reponse = fournisseur.completer(_requete())

    assert reponse.modele == "openai/gpt-oss-120b"
    assert reponse.tokens_entree == 120
    assert reponse.tokens_sortie == 40
    assert reponse.latence_ms == 250
    # Coût réel, calculé depuis les tarifs configurés (0,33 $/M en entrée,
    # 0,71 $/M en sortie pour gpt-oss-120b).
    assert reponse.cout_usd == pytest.approx(
        (120 * 0.33 + 40 * 0.71) / 1_000_000,
        rel=1e-6,
    )
    assert reponse.quotas["x-ratelimit-remaining-requests"] == "999"


def test_la_sortie_structuree_est_envoyee_en_mode_strict() -> None:
    """La charge utile porte `strict: true` et le schéma de l'agent."""
    capture: dict = {}

    def gestionnaire(requete: httpx.Request) -> httpx.Response:
        capture["charge"] = json.loads(requete.content)
        return _reponse()

    fournisseur = _fournisseur(gestionnaire)
    schema = {"type": "object", "properties": {}, "required": [], "additionalProperties": False}
    fournisseur.completer(_requete(schema=schema, nom_schema="sortie_test"))

    format_sortie = capture["charge"]["response_format"]
    assert format_sortie["type"] == "json_schema"
    assert format_sortie["json_schema"]["strict"] is True
    assert format_sortie["json_schema"]["name"] == "sortie_test"
    assert format_sortie["json_schema"]["schema"] == schema


def test_une_reponse_non_json_est_rejetee() -> None:
    """Une réponse illisible est refusée : elle ne devient jamais un contenu."""

    def gestionnaire(_requete: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            content=b"pas du json",
            request=httpx.Request("POST", f"{BASE}/chat/completions"),
        )

    fournisseur = _fournisseur(gestionnaire)
    with pytest.raises(SortieInvalide):
        fournisseur.completer(_requete())


def test_une_reponse_sans_contenu_est_rejetee() -> None:
    """Une réponse vide est refusée plutôt que stockée."""

    def gestionnaire(_requete: httpx.Request) -> httpx.Response:
        return _reponse(200, corps={"model": "x", "choices": [], "usage": {}})

    fournisseur = _fournisseur(gestionnaire)
    with pytest.raises(SortieInvalide):
        fournisseur.completer(_requete())


# --------------------------------------------------------------------------
# Quota
# --------------------------------------------------------------------------


def test_un_429_leve_quota_depasse_sans_rejouer() -> None:
    """Un quota atteint n'est jamais rejoué en boucle : le job attend."""
    appels = 0

    def gestionnaire(_requete: httpx.Request) -> httpx.Response:
        nonlocal appels
        appels += 1
        return _reponse(429, entetes={"retry-after": "42"})

    fournisseur = _fournisseur(gestionnaire)
    with pytest.raises(QuotaDepasse) as erreur:
        fournisseur.completer(_requete())

    assert erreur.value.code == "QUOTA_ATTEINT"
    assert appels == 1, "un quota atteint ne doit pas être rejoué"
    # Le délai demandé par le fournisseur est transporté jusqu'au worker :
    # sans lui, le travail attendrait le lendemain alors que la fenêtre
    # par minute se reconstitue en quelques secondes.
    assert erreur.value.delai_s == pytest.approx(42.0)


# --------------------------------------------------------------------------
# Panne et reprises
# --------------------------------------------------------------------------


def test_un_5xx_est_reprise_puis_abandonne() -> None:
    """Une panne du fournisseur est rejouée un nombre borné de fois."""
    appels = 0

    def gestionnaire(_requete: httpx.Request) -> httpx.Response:
        nonlocal appels
        appels += 1
        return _reponse(503)

    fournisseur = _fournisseur(gestionnaire, max_retries=2)
    with pytest.raises(ErreurLLM) as erreur:
        fournisseur.completer(_requete())

    assert erreur.value.code == "ERREUR_FOURNISSEUR"
    assert appels == 3, "1 essai + 2 reprises"


def test_un_5xx_puis_un_succes_redonne_la_main() -> None:
    """Une reprise qui réussit ne laisse aucun échec au compteur du circuit."""
    appels = 0

    def gestionnaire(_requete: httpx.Request) -> httpx.Response:
        nonlocal appels
        appels += 1
        if appels == 1:
            return _reponse(500)
        return _reponse(200)

    fournisseur = _fournisseur(gestionnaire, max_retries=2)
    reponse = fournisseur.completer(_requete())

    assert appels == 2
    assert reponse.tokens_entree == 120
    assert fournisseur.breaker.ouvert is False


def test_un_delai_depasse_est_borne() -> None:
    """Un timeout est rejoué, puis abandonné avec un code explicite."""
    appels = 0

    def gestionnaire(requete: httpx.Request) -> httpx.Response:
        nonlocal appels
        appels += 1
        raise httpx.ReadTimeout("trop long", request=requete)

    fournisseur = _fournisseur(gestionnaire, max_retries=1)
    with pytest.raises(ErreurLLM) as erreur:
        fournisseur.completer(_requete())

    assert erreur.value.code == "DELAI_DEPASSE"
    assert appels == 2


def test_un_4xx_non_quota_n_est_pas_rejoue() -> None:
    """Une requête refusée (400) n'est pas rejouée : rejouer ne servirait à rien."""
    appels = 0

    def gestionnaire(_requete: httpx.Request) -> httpx.Response:
        nonlocal appels
        appels += 1
        return _reponse(400)

    fournisseur = _fournisseur(gestionnaire)
    with pytest.raises(ErreurLLM) as erreur:
        fournisseur.completer(_requete())

    assert erreur.value.code == "REQUETE_REFUSEE"
    assert appels == 1


# --------------------------------------------------------------------------
# Le plafond de tokens par minute
#
# Le palier gratuit compte les tokens d'entrée **et** de sortie dans un
# plafond par minute. Une requête trop large est refusée par le
# fournisseur avec un `413` : le serveur doit la reconnaître comme un
# quota — et non comme une panne — pour que le travail reparte au tour
# suivant au lieu d'être perdu.
# --------------------------------------------------------------------------


def test_un_413_sur_les_tokens_est_un_quota_et_non_une_panne() -> None:
    """Un `413` « tokens » est un quota : le travail attend, il ne meurt pas."""
    appels = 0

    def gestionnaire(_requete: httpx.Request) -> httpx.Response:
        nonlocal appels
        appels += 1
        return _reponse(
            413,
            corps={
                "error": {
                    "message": "Request too large ... Limit 8000, Requested 12825",
                    "type": "tokens",
                    "code": "rate_limit_exceeded",
                }
            },
            entetes={"retry-after": "17"},
        )

    fournisseur = _fournisseur(gestionnaire)
    with pytest.raises(QuotaDepasse) as erreur:
        fournisseur.completer(_requete())

    assert erreur.value.code == "QUOTA_ATTEINT"
    assert erreur.value.delai_s == pytest.approx(17.0)
    assert appels == 1, "un quota atteint ne doit pas être rejoué dans la seconde"


def test_un_413_sans_mention_de_tokens_est_refuse() -> None:
    """Un `413` qui ne parle pas de tokens reste un refus dur."""
    appels = 0

    def gestionnaire(_requete: httpx.Request) -> httpx.Response:
        nonlocal appels
        appels += 1
        return _reponse(
            413,
            corps={"error": {"message": "Payload too large", "type": "request"}},
        )

    fournisseur = _fournisseur(gestionnaire)
    with pytest.raises(ErreurLLM) as erreur:
        fournisseur.completer(_requete())

    assert erreur.value.code == "REQUETE_REFUSEE"
    assert appels == 1


def test_une_requete_trop_large_est_refusee_avant_le_reseau() -> None:
    """Le plafond est vérifié **avant** l'appel : rien ne part à la décharge.

    Le fournisseur compte les tokens d'entrée et les tokens de sortie
    demandés dans le même plafond. Une requête qui dépasse ce plafond
    serait refusée par lui ; le serveur le voit **avant**, et le dit avec
    un code explicite : le lot est trop grand, il doit être réduit.
    """
    appels = 0

    def gestionnaire(_requete: httpx.Request) -> httpx.Response:  # pragma: no cover
        nonlocal appels
        appels += 1
        return _reponse(200)

    fournisseur = _fournisseur(gestionnaire)
    with pytest.raises(ErreurLLM) as erreur:
        fournisseur.completer(
            _requete(
                messages=[{"role": "user", "content": "x" * 60_000}],
                max_tokens=4_096,
            )
        )

    assert erreur.value.code == "DEMANDE_TROP_LARGE"
    assert appels == 0, "aucun octet ne doit partir"


def test_une_requete_qui_tient_dans_le_plafond_part_normalement() -> None:
    """Une requête modeste n'est pas refusée par la vérification de taille."""
    appels = 0

    def gestionnaire(_requete: httpx.Request) -> httpx.Response:
        nonlocal appels
        appels += 1
        return _reponse(200)

    fournisseur = _fournisseur(gestionnaire)
    reponse = fournisseur.completer(_requete(max_tokens=1_024))

    assert appels == 1
    assert reponse.tokens_sortie == 40


# --------------------------------------------------------------------------
# Génération non conforme
#
# Groq répond `400` quand la génération ne produit pas un document
# conforme au schéma demandé. La requête est alors bonne : c'est la
# réponse qui ne l'est pas. Rejouer le lot est utile.
# --------------------------------------------------------------------------


def test_un_400_sur_une_sortie_non_conforme_est_rejoue() -> None:
    """Une génération non conforme est rejouée, puis peut réussir."""
    appels = 0

    def gestionnaire(_requete: httpx.Request) -> httpx.Response:
        nonlocal appels
        appels += 1
        if appels == 1:
            return _reponse(
                400,
                corps={
                    "error": {
                        "message": "Failed to validate JSON. Please adjust your prompt.",
                        "type": "invalid_request_error",
                        "code": "json_validate_failed",
                    }
                },
            )
        return _reponse(200)

    fournisseur = _fournisseur(gestionnaire, max_retries=2)
    reponse = fournisseur.completer(_requete())

    assert appels == 2
    assert reponse.tokens_sortie == 40


def test_un_400_de_requete_malformee_n_est_pas_rejoue() -> None:
    """Un 400 qui ne vient pas de la sortie n'est pas rejoué."""
    appels = 0

    def gestionnaire(_requete: httpx.Request) -> httpx.Response:
        nonlocal appels
        appels += 1
        return _reponse(
            400,
            corps={
                "error": {
                    "message": "Unsupported parameter: 'foo'.",
                    "type": "invalid_request_error",
                    "code": "invalid_parameter",
                }
            },
        )

    fournisseur = _fournisseur(gestionnaire, max_retries=2)
    with pytest.raises(ErreurLLM) as erreur:
        fournisseur.completer(_requete())

    assert erreur.value.code == "REQUETE_REFUSEE"
    assert appels == 1


def test_le_motif_du_refus_est_technique_et_sans_contenu() -> None:
    """Le motif d'un refus est le type et le code : jamais le contenu produit."""
    appels = 0

    def gestionnaire(_requete: httpx.Request) -> httpx.Response:
        nonlocal appels
        appels += 1
        return _reponse(
            400,
            corps={
                "error": {
                    "message": "Unsupported parameter",
                    "type": "invalid_request_error",
                    "code": "invalid_parameter",
                    "failed_generation": "un contenu que le collaborateur a écrit",
                }
            },
        )

    fournisseur = _fournisseur(gestionnaire)
    with pytest.raises(ErreurLLM) as erreur:
        fournisseur.completer(_requete())

    assert "invalid_request_error" in str(erreur.value)
    assert "invalid_parameter" in str(erreur.value)
    assert "un contenu que le collaborateur a écrit" not in str(erreur.value)


# --------------------------------------------------------------------------
# L'effort de raisonnement
#
# Les modèles de raisonnement consomment le budget de tokens **avant** de
# répondre : sans réglage, un lot structuré peut être entièrement
# consommé par le raisonnement. Le paramètre est piloté par modèle, et
# n'est envoyé qu'aux modèles qui le déclarent.
# --------------------------------------------------------------------------


def test_l_effort_de_raisonnement_est_envoye_par_modele(monkeypatch) -> None:
    """Le paramètre va au modèle qui le déclare, et à lui seul."""
    from app.core.config import settings

    monkeypatch.setattr(
        settings,
        "llm_reasoning_effort",
        '{"openai/gpt-oss-120b": "low"}',
    )
    capture: dict = {}

    def gestionnaire(requete: httpx.Request) -> httpx.Response:
        capture["charge"] = json.loads(requete.content)
        return _reponse(200)

    fournisseur = _fournisseur(gestionnaire)
    fournisseur.completer(_requete(modele="openai/gpt-oss-120b"))

    assert capture["charge"]["reasoning_effort"] == "low"

    capture.clear()
    fournisseur.completer(_requete(modele="qwen/qwen3.8-27b"))

    assert "reasoning_effort" not in capture["charge"]


# --------------------------------------------------------------------------
# Modèle indisponible et repli
# --------------------------------------------------------------------------


def test_un_404_bascule_sur_le_modele_de_repli() -> None:
    """Un modèle retiré du compte fait basculer sur le suivant."""
    modeles: list[str] = []

    def gestionnaire(requete: httpx.Request) -> httpx.Response:
        charge = json.loads(requete.content)
        modeles.append(charge["model"])
        if charge["model"] == "openai/gpt-oss-120b":
            return _reponse(404, corps={"error": {"message": "no access"}})
        return _reponse(
            200,
            corps={
                "model": "openai/gpt-oss-20b",
                "choices": [
                    {
                        "message": {
                            "content": '{"experiences": [], "certifications": [], '
                            '"projects": [], "tools": []}'
                        },
                        "finish_reason": "stop",
                    }
                ],
                "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_time": 0.1},
            },
        )

    fournisseur = _fournisseur(gestionnaire)
    reponse = fournisseur.completer(_requete())

    assert modeles[0] == "openai/gpt-oss-120b"
    assert modeles[1] == "openai/gpt-oss-20b"
    # La trace conserve le modèle **réellement** utilisé.
    assert reponse.modele == "openai/gpt-oss-20b"


def test_un_404_sur_tous_les_modeles_leve_une_erreur() -> None:
    """Si aucun modèle de la chaîne n'est accessible, l'erreur est explicite."""

    def gestionnaire(_requete: httpx.Request) -> httpx.Response:
        return _reponse(404, corps={"error": {"message": "no access"}})

    fournisseur = _fournisseur(gestionnaire)
    with pytest.raises(ModeleIndisponible):
        fournisseur.completer(_requete())


# --------------------------------------------------------------------------
# Circuit breaker
# --------------------------------------------------------------------------


def test_le_circuit_s_ouvre_apres_cinq_echecs() -> None:
    """Cinq échecs consécutifs ouvrent le circuit : plus aucun appel part."""

    def gestionnaire(_requete: httpx.Request) -> httpx.Response:
        return _reponse(500)

    fournisseur = _fournisseur(gestionnaire, max_retries=0)
    for _ in range(5):
        with pytest.raises(ErreurLLM):
            fournisseur.completer(_requete())

    assert fournisseur.breaker.ouvert is True

    # Un appel supplémentaire ne touche plus le réseau.
    with pytest.raises(CircuitOuvert):
        fournisseur.completer(_requete())


def test_un_succes_referme_le_circuit() -> None:
    """Un appel réussi remet le compteur d'échecs à zéro."""

    def gestionnaire(requete: httpx.Request) -> httpx.Response:
        if "compteur" not in gestionnaire.__dict__:
            gestionnaire.__dict__["compteur"] = 0
        gestionnaire.__dict__["compteur"] += 1
        if gestionnaire.__dict__["compteur"] <= 3:
            return _reponse(500)
        return _reponse(200)

    fournisseur = _fournisseur(gestionnaire, max_retries=0)
    for _ in range(3):
        with pytest.raises(ErreurLLM):
            fournisseur.completer(_requete())

    fournisseur.completer(_requete())

    assert fournisseur.breaker.ouvert is False


def test_le_circuit_se_referme_apres_son_duree() -> None:
    """Le circuit se referme tout seul : le service ne reste pas bloqué."""
    breaker = CircuitBreaker(seuil=1, duree_s=0.01)
    breaker.enregistrer_echec()
    assert breaker.ouvert is True

    import time

    time.sleep(0.02)

    assert breaker.ouvert is False


# --------------------------------------------------------------------------
# Confidentialité
# --------------------------------------------------------------------------


def test_les_donnees_reelles_sont_bloquees_tant_que_le_zdr_n_est_pas_prouve(
    monkeypatch,
) -> None:
    """Le garde-fou bloque l'appel **avant** tout accès réseau.

    Tant que la rétention zéro du compte Groq n'est pas prouvée, aucune
    donnée réelle de collaborateur ne sort du serveur. Le refus est
    fail-closed : une charge utile qui oublie de se déclarer synthétique
    est refusée, pas envoyée.
    """
    from app.core.config import settings

    monkeypatch.setattr(settings, "llm_allow_real_data", False)
    appels = 0

    def gestionnaire(_requete: httpx.Request) -> httpx.Response:  # pragma: no cover
        nonlocal appels
        appels += 1
        return _reponse(200)

    fournisseur = _fournisseur(gestionnaire)
    with pytest.raises(ErreurLLM) as erreur:
        fournisseur.completer(_requete(donnees_reelles=True))

    assert erreur.value.code == "DONNEES_REELLES_BLOQUEES"
    assert appels == 0, "aucun octet ne doit partir"


def test_le_zdr_prouve_autorise_les_donnees_reelles(monkeypatch) -> None:
    """Une fois la rétention zéro prouvée, l'appel réel est possible."""
    from app.core.config import settings

    monkeypatch.setattr(settings, "llm_allow_real_data", True)

    def gestionnaire(_requete: httpx.Request) -> httpx.Response:
        return _reponse(200)

    fournisseur = _fournisseur(gestionnaire)
    reponse = fournisseur.completer(_requete(donnees_reelles=True))

    assert reponse.tokens_entree == 120


def test_une_charge_synthetique_passe_meme_sans_zdr() -> None:
    """Une charge synthétique n'est pas bloquée : elle ne porte pas de donnée réelle."""
    from app.core.config import settings

    assert settings.llm_allow_real_data is False

    def gestionnaire(_requete: httpx.Request) -> httpx.Response:
        return _reponse(200)

    fournisseur = _fournisseur(gestionnaire)
    reponse = fournisseur.completer(_requete())

    assert reponse.tokens_sortie == 40


def test_le_journal_ne_contient_ni_contenu_ni_cle(caplog) -> None:
    """Le journal du fournisseur ne mentionne ni la clé ni le contenu."""
    import logging

    caplog.set_level(logging.DEBUG, logger="workadapt.llm")

    def gestionnaire(_requete: httpx.Request) -> httpx.Response:
        return _reponse(429, entetes={"retry-after": "1"})

    fournisseur = _fournisseur(gestionnaire, cle="gsk_super_secret")
    with pytest.raises(QuotaDepasse):
        fournisseur.completer(_requete())

    journal = "\n".join(record.getMessage() for record in caplog.records)
    assert "gsk_super_secret" not in journal
    assert "Analyse ce document" not in journal


def test_sans_cle_aucun_appel_n_est_tente() -> None:
    """Sans clé, le fournisseur refuse de partir : aucun appel sortant."""

    def gestionnaire(_requete: httpx.Request) -> httpx.Response:  # pragma: no cover
        raise AssertionError("aucun appel ne doit partir")

    fournisseur = _fournisseur(gestionnaire, cle="")
    with pytest.raises(ErreurLLM) as erreur:
        fournisseur.completer(_requete())

    assert erreur.value.code == "FOURNISSEUR_NON_CONFIGURE"


def test_le_smoke_test_liste_les_modeles_sans_secret() -> None:
    """Le smoke test renvoie les identifiants observés, jamais la clé."""

    def gestionnaire(_requete: httpx.Request) -> httpx.Response:
        return _reponse(200, corps={"data": [{"id": "openai/gpt-oss-120b"}]})

    fournisseur = _fournisseur(gestionnaire, cle="gsk_super_secret")
    etat = fournisseur.smoke_test()

    assert etat["configure"] is True
    assert etat["statut"] == 200
    assert etat["modeles"] == ["openai/gpt-oss-120b"]
    assert "gsk_super_secret" not in json.dumps(etat)
