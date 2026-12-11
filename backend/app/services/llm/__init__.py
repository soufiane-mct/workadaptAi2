"""Socle LLM — façade publique.

Ce paquet est le **seul** point d'entrée des agents vers un modèle. Il
expose :

- la construction du fournisseur (Groq, unique fournisseur du V1) ;
- le catalogue des modèles et de leurs tarifs ;
- la génération et la vérification des schémas stricts ;
- les erreurs du socle, à traiter explicitement ;
- le suivi des quotas.

Un agent n'importe **jamais** `httpx` ni l'URL de Groq : il passe par
cette façade. C'est ce qui garantit qu'un seul fournisseur est implémenté,
que la clé d'API ne sort jamais du backend, et qu'un changement de
fournisseur ne touche aucun agent.

> **Note de nommage.** La fonction `catalogue()` exportée ici porte le
> même nom que le sous-module `app.services.llm.catalogue` : l'attribut
> `app.services.llm.catalogue` désigne donc la **fonction**. Pour
> atteindre le module, passer par
> `from app.services.llm.catalogue import ...` (forme utilisée partout
> dans le code) ou par `importlib.import_module(...)`.
"""

from __future__ import annotations

import contextlib
import threading
from typing import Any

import httpx

from app.core.config import settings
from app.services.llm.base import (
    CircuitOuvert,
    CoutDepasse,
    ErreurLLM,
    FournisseurLLM,
    ModeleIndisponible,
    ModeleLLM,
    QuotaDepasse,
    ReponseLLM,
    RequeteLLM,
    SortieInvalide,
)
from app.services.llm.catalogue import (
    CatalogueModeles,
    ConfigurationLLMInvalide,
    catalogue,
    chaines_de_repli,
    cout_de,
    identifiants_configures,
    modele_de,
)
from app.services.llm.groq import CircuitBreaker, GroqFournisseur
from app.services.llm.schema_generator import (
    SchemaNonStrict,
    est_strict,
    schema_strict,
    verifier_strict,
)

__all__ = [
    "CatalogueModeles",
    "CircuitBreaker",
    "CircuitOuvert",
    "ConfigurationLLMInvalide",
    "CoutDepasse",
    "ErreurLLM",
    "FournisseurLLM",
    "GroqFournisseur",
    "ModeleIndisponible",
    "ModeleLLM",
    "QuotaDepasse",
    "ReponseLLM",
    "RequeteLLM",
    "SchemaNonStrict",
    "SortieInvalide",
    "catalogue",
    "chaines_de_repli",
    "configuration_llm",
    "cout_de",
    "est_strict",
    "fournisseur",
    "identifiants_configures",
    "modele_de",
    "reinitialiser_fournisseur",
    "schema_strict",
    "sante_llm",
    "verifier_strict",
]

#: Fournisseur construit à la demande, puis réutilisé.
_FOURNISSEUR: GroqFournisseur | None = None
#: Verrou de construction : deux requêtes simultanées ne doivent pas
#: créer deux clients HTTP.
_VERROU = threading.Lock()


def fournisseur(client: httpx.Client | None = None) -> GroqFournisseur:
    """Fournisseur LLM du serveur.

    Le client est construit une fois et réutilisé : c'est lui qui porte
    le pool de connexions, et il faut fermer l'application proprement.
    """
    global _FOURNISSEUR
    if client is not None:
        return GroqFournisseur.depuis_configuration(client=client)
    with _VERROU:
        if _FOURNISSEUR is None:
            _FOURNISSEUR = GroqFournisseur.depuis_configuration()
        return _FOURNISSEUR


def reinitialiser_fournisseur() -> None:
    """Referme le client HTTP du fournisseur.

    Appelé à l'arrêt de l'application, et par les tests entre deux cas.
    """
    global _FOURNISSEUR
    with _VERROU:
        if _FOURNISSEUR is not None:
            with contextlib.suppress(Exception):  # fermeture best-effort
                _FOURNISSEUR.client.close()
            _FOURNISSEUR = None


def configuration_llm() -> dict[str, Any]:
    """Configuration effective, **sans secret**.

    Elle sert à la santé du service et à la documentation d'exploitation :
    aucun secret n'y figure, et la clé n'est jamais journalisée.
    """
    try:
        table = catalogue()
    except ConfigurationLLMInvalide as erreur:
        return {
            "configure": False,
            "erreur": str(erreur),
            "modeles": [],
            "donnees_reelles_autorisees": settings.llm_allow_real_data,
        }

    return {
        "configure": settings.llm_configure,
        "fournisseur": "groq",
        "modeles": [
            {
                "cle": modele.cle,
                "identifiant": modele.identifiant,
                "statut": modele.statut,
                "prix_entree_usd": modele.prix_entree_usd,
                "prix_sortie_usd": modele.prix_sortie_usd,
            }
            for modele in sorted(table.modeles.values(), key=lambda m: m.cle)
        ],
        "delai_s": settings.llm_timeout_s,
        "reprises_max": settings.llm_max_retries,
        "concurrence_max": settings.llm_max_concurrency,
        "plafond_requetes_jour": settings.llm_daily_request_budget,
        "plafond_tokens_jour": settings.llm_daily_token_budget,
        "plafond_tokens_minute": settings.llm_minute_token_budget,
        "plafond_cout_jour_usd": settings.llm_daily_cost_budget_usd,
        # Tant que la rétention zéro n'est pas prouvée, les agents ne
        # reçoivent que des contenus synthétiques.
        "donnees_reelles_autorisees": settings.llm_allow_real_data,
    }


def sante_llm() -> dict[str, Any]:
    """Santé du fournisseur, sans secret et sans appel réseau.

    L'état du circuit et la présence de la clé suffisent à dire si le
    service peut répondre. Le *smoke test* réseau, lui, est déclenché
    séparément, au démarrage, et journalisé.
    """
    configuration = configuration_llm()
    circuit = fournisseur().breaker
    return {
        **configuration,
        "circuit_ouvert": circuit.ouvert,
        "circuit_temps_restant_s": round(circuit.temps_restant(), 1),
    }
