"""Types partagés du socle LLM.

Ce module définit le **contrat** entre les agents et le fournisseur. Un
agent ne connaît que ces types : il ne connaît ni Groq, ni HTTP, ni le
format de la réponse brute. C'est ce qui permet de changer de fournisseur
un jour sans réécrire un agent.

Aucun secret, aucune donnée personnelle ne transite par ces types : une
requête porte un contenu déjà pseudonymisé, et une réponse porte un contenu
déjà validé par le schéma.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable


def estimer_tokens_entree(
    messages: list[dict[str, Any]],
    schema: dict[str, Any] | None,
) -> int:
    """Nombre de tokens **estimés** pour l'entrée d'une requête LLM.

    L'estimation est **prudente** : elle survole volontairement le nombre
    réel de tokens, pour que la vérification de taille refuse une requête
    *avant* le réseau, plutôt que de la laisser refusée par le fournisseur
    avec un message opaque.

    Le ratio retenu est de trois caractères par token : le français
    technique et le JSON en produisent un peu plus que la moyenne
    anglaise. Un surplus de tokens ne coûte qu'un appel refusé de plus ;
    un déficit ferait échouer la génération.

    Cette fonction est partagée entre le fournisseur (qui refuse une
    requête trop grande) et les agents qui découpent leurs lots : les deux
    appliquent ainsi **la même** règle de budget.
    """
    total = 0
    for message in messages:
        total += len(str(message.get("content") or ""))
    if schema is not None:
        total += len(json.dumps(schema, ensure_ascii=False))
    return int(total / 3.0) + 64


class ErreurLLM(Exception):
    """Erreur du socle LLM.

    Le message ne contient jamais le contenu envoyé, ni la clé d'API : il
    décrit la **situation** (statut HTTP, type d'erreur), pas la donnée.
    """

    #: Code stable, utilisé pour tracer la cause sans exposer de détail.
    code: str = "ERREUR_LLM"

    def __init__(self, message: str, *, code: str | None = None) -> None:
        super().__init__(message)
        if code is not None:
            self.code = code


class QuotaDepasse(ErreurLLM):
    """Le fournisseur refuse l'appel : quota atteint (429).

    Le travail n'est **pas** perdu : le job reste en attente et repart
    quand le quota se reconstitue. Aucune erreur n'est exposée à
    l'utilisateur : l'interface affiche « génération IA temporairement
    indisponible ».

    Attention à la distinction entre les **deux** quotas :

    - le quota **quotidien** du produit (organisation, collaborateur) est
      vérifié *avant* l'appel, et il se reconstitue à l'ouverture de la
      journée ;
    - le quota **du fournisseur** (fenêtre par minute) est découvert *après*
      l'appel, et il se reconstitue en quelques secondes.

    Confondre les deux fait attendre un travail jusqu'au lendemain alors
    que le fournisseur serait disponible au bout de quelques secondes.
    `delai_s` porte donc le délai demandé par le fournisseur
    (`retry-after`), et c'est au worker de s'en servir.
    """

    code = "QUOTA_ATTEINT"

    #: Délai demandé par le fournisseur avant une nouvelle tentative, en
    #: secondes. Zéro signifie « délai inconnu » : le worker applique
    #: alors son délai par défaut, borné.
    delai_s: float = 0.0

    def __init__(
        self,
        message: str,
        *,
        delai_s: float = 0.0,
        code: str | None = None,
    ) -> None:
        super().__init__(message, code=code)
        self.delai_s = max(0.0, float(delai_s))


class ModeleIndisponible(ErreurLLM):
    """Le modèle demandé n'existe plus ou n'est pas accessible (404).

    L'appelant bascule alors sur le modèle de repli de la table de
    configuration, et la bascule est tracée.
    """

    code = "MODELE_INDISPONIBLE"


class CircuitOuvert(ErreurLLM):
    """Le circuit breaker est ouvert : aucun appel n'est tenté.

    C'est la protection contre la panne prolongée : on cesse d'appeler un
    fournisseur qui échoue, au lieu de multiplier les erreurs.
    """

    code = "CIRCUIT_OUVERT"


class SortieInvalide(ErreurLLM):
    """La sortie du modèle ne respecte pas le schéma attendu.

    La sortie est **rejetée** : elle n'est jamais stockée, et jamais
    présentée comme le résultat d'un agent.
    """

    code = "SORTIE_INVALIDE"


class CoutDepasse(ErreurLLM):
    """Le plafond quotidien de coût serait dépassé par cet appel."""

    code = "COUT_DEPASSE"


@dataclass(frozen=True)
class ModeleLLM:
    """Un modèle utilisable, avec son tarif de référence.

    Les identifiants de modèles ne sont **jamais figés dans le code** :
    ils viennent de la table de configuration `LLM_MODELS`.
    """

    #: Clé de rôle : `principal`, `quotidien`, `repli`.
    cle: str
    #: Identifiant du modèle chez le fournisseur.
    identifiant: str
    #: Prix d'entrée, en dollars US par million de tokens.
    prix_entree_usd: float
    #: Prix de sortie, en dollars US par million de tokens.
    prix_sortie_usd: float
    #: Statut de disponibilité : `production` ou `preview`.
    statut: str = "production"

    def cout(self, tokens_entree: int, tokens_sortie: int) -> float:
        """Coût réel d'un appel, en dollars US.

        Le calcul est fait à partir des tarifs **configurés** : aucun
        coût n'est estimé, et aucun coût n'est codé en dur.
        """
        return (
            tokens_entree * self.prix_entree_usd + tokens_sortie * self.prix_sortie_usd
        ) / 1_000_000


@dataclass(frozen=True)
class RequeteLLM:
    """Un appel LLM, déjà pseudonymisé et validé côté agent."""

    #: Identifiant Groq du modèle demandé.
    modele: str
    #: Messages du dialogue, au format OpenAI.
    messages: list[dict[str, Any]]
    #: Schéma JSON strict de la sortie attendue, ou `None` pour une
    #: réponse libre.
    schema: dict[str, Any] | None = None
    #: Nom du schéma, exigé par l'API de sortie structurée.
    nom_schema: str = "sortie"
    #: Température. Les agents de production restent sur une valeur basse :
    #: ils décrivent, ils ne speculate pas.
    temperature: float = 0.2
    #: Plafond de tokens de sortie.
    max_tokens: int = 2_048
    #: Nom de l'agent appelant, pour la traçabilité.
    agent: str = ""
    #: Décalage aléatoire, pour éviter que deux agents identiques ne
    #: produisent exactement la même formulation.
    seed: int | None = None
    #: Vrai si la requête transporte des données **réelles** de collaborateur.
    #:
    #: La valeur par défaut est `True` : une charge utile est présumée
    #: contenir des données personnelles tant qu'elle ne déclare pas le
    #: contraire. C'est un garde-fou « fail-closed » : un agent qui
    #: oublierait de se déclarer synthétique voit son envoi **bloqué**
    #: tant que la rétention zéro du fournisseur n'est pas prouvée.
    donnees_reelles: bool = True

    def empreinte_entree(self) -> str:
        """SHA-256 de l'entrée, sans donnée personnelle.

        L'empreinte permet de vérifier qu'une sortie a bien été produite
        à partir de l'entrée attendue, **sans** conserver l'entrée.
        """
        charge = json.dumps(
            {
                "modele": self.modele,
                "messages": self.messages,
                "schema": self.schema,
                "temperature": self.temperature,
                "max_tokens": self.max_tokens,
            },
            ensure_ascii=False,
            sort_keys=True,
        )
        return hashlib.sha256(charge.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class ReponseLLM:
    """Une réponse LLM validée, mesurée et datée."""

    #: Contenu textuel produit par le modèle (JSON si la sortie est
    #: structurée).
    contenu: str
    #: Modèle **réellement** utilisé : il peut différer du modèle demandé
    #: en cas de repli, et c'est la trace qui l'atteste.
    modele: str
    #: Tokens d'entrée, mesurés par le fournisseur.
    tokens_entree: int
    #: Tokens de sortie, mesurés par le fournisseur.
    tokens_sortie: int
    #: Latence de l'appel, en millisecondes.
    latence_ms: int
    #: Coût réel de l'appel, en dollars US.
    cout_usd: float
    #: Raison de fin rapportée par le fournisseur.
    finish_reason: str = "stop"
    #: En-têtes de quota observés, pour l'anticipation.
    quotas: dict[str, str] = field(default_factory=dict)

    def empreinte_sortie(self) -> str:
        """SHA-256 de la sortie produite."""
        return hashlib.sha256(self.contenu.encode("utf-8")).hexdigest()


@runtime_checkable
class FournisseurLLM(Protocol):
    """Ce qu'un agent attend d'un fournisseur.

    Une seule implémentation existe en V1 (Groq). L'abstraction n'existe
    pas pour multiplier les fournisseurs : elle existe pour que le jour
    où le choix change, ce soit **le fournisseur** qui change, pas les
    agents.
    """

    def completer(self, requete: RequeteLLM) -> ReponseLLM:
        """Exécute un appel et renvoie une réponse validée."""
        ...

    def modeles_disponibles(self) -> list[str]:
        """Identifiants de modèles que le fournisseur accepte réellement."""
        ...

    def configure(self) -> bool:
        """Vrai si le fournisseur est utilisable (clé présente, etc.)."""
        ...
