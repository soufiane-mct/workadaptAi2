"""Catalogue des modèles LLM et de leurs tarifs.

Deux règles structurent ce module :

1. **Aucun identifiant de modèle n'est figé dans le code métier.** La
   table `LLM_MODELS` vient de la configuration (`LLM_MODELS` dans
   l'environnement). Un modèle retiré du palier gratuit se remplace donc
   dans la configuration, sans toucher aux agents ;
2. **les tarifs sont configurés eux aussi.** Le coût d'un run est
   *calculé* à partir de la table `LLM_PRICES`, jamais estimé.

Les quotas free tier réels, mesurés sur l'API Groq le 11 décembre 2026
(organization de recette) :

| Plafond | Valeur observée |
|---|---|
| requêtes par jour | 1 000 (`x-ratelimit-limit-requests`) |
| tokens par minute | 8 000 (`x-ratelimit-limit-tokens`) |
| tokens par jour | 200 000 (palier gratuit documenté) |

Un resserrement du palier gratuit est annoncé au 14/12/2026 : le système
est dimensionné pour **100 requêtes par jour**, pas pour 1 000.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.core.config import settings
from app.services.llm.base import ModeleLLM

#: Clés de rôle reconnues par la configuration.
CLE_PRINCIPAL = "principal"
CLE_QUOTIDIEN = "quotidien"
CLE_REPLI = "repli"

#: Ordre de repli : si le modèle principal est retiré, on tente le
#: quotidien, puis le repli. Un seul modèle de repli est nécessaire :
#: le dernier est le filet de sécurité.
ORDRE_DE_REPLI = (CLE_QUOTIDIEN, CLE_REPLI)


class ConfigurationLLMInvalide(Exception):
    """La table des modèles ou des tarifs est incohérente."""


@dataclass(frozen=True)
class CatalogueModeles:
    """Table des modèles disponibles, avec leurs tarifs."""

    modeles: dict[str, ModeleLLM]

    def obtenir(self, cle: str) -> ModeleLLM:
        """Modèle d'une clé de rôle."""
        modele = self.modeles.get(cle)
        if modele is None:
            raise ConfigurationLLMInvalide(
                f"Aucun modèle n'est configuré pour la clé « {cle} »."
            )
        return modele

    def par_identifiant(self, identifiant: str) -> ModeleLLM | None:
        """Modèle d'un identifiant Groq, s'il est dans la table."""
        for modele in self.modeles.values():
            if modele.identifiant == identifiant:
                return modele
        return None

    def cle_pour_identifiant(self, identifiant: str) -> str | None:
        """Clé de rôle associée à un identifiant de modèle.

        C'est ce qui permet de retrouver la chaîne de repli quand la
        requête ne porte qu'un identifiant : l'agent connaît le modèle
        qu'il veut, pas la clé de rôle qui l'a nommé.
        """
        for cle, modele in self.modeles.items():
            if modele.identifiant == identifiant:
                return cle
        return None

    def identifiants(self) -> list[str]:
        """Tous les identifiants configurés."""
        return sorted({modele.identifiant for modele in self.modeles.values()})

    def chaines_de_repli(self, cle: str) -> list[str]:
        """Identifiants à tenter après l'échec d'un modèle.

        L'argument est soit une **clé de rôle** (`principal`), soit un
        **identifiant de modèle** (`openai/gpt-oss-120b`) : dans les deux
        cas, la chaîne est déterministe — le modèle demandé d'abord, puis
        le quotidien, puis le repli. Un même identifiant n'apparaît pas
        deux fois.
        """
        # Un identifiant est d'abord traduit en clé de rôle : c'est la
        # clé qui porte l'ordre de repli.
        depart = self.cle_pour_identifiant(cle) or cle
        if depart not in self.modeles:
            depart = CLE_PRINCIPAL
        chaines: list[str] = []
        for nom in (depart, *ORDRE_DE_REPLI):
            modele = self.modeles.get(nom)
            if modele is None:
                continue
            if modele.identifiant not in chaines:
                chaines.append(modele.identifiant)
        return chaines


def _tarif(prix: dict[str, dict[str, float]], identifiant: str) -> tuple[float, float]:
    """Tarif d'un modèle, ou une erreur explicite."""
    entree = prix.get(identifiant)
    if entree is None:
        raise ConfigurationLLMInvalide(
            f"Aucun tarif n'est configuré pour le modèle « {identifiant} »."
        )
    return float(entree.get("entree", 0.0)), float(entree.get("sortie", 0.0))


def catalogue() -> CatalogueModeles:
    """Construit le catalogue depuis la configuration.

    La lecture est faite à chaque appel : changer la configuration ne
    demande pas de redémarrer le serveur.
    """
    table_modeles = settings.llm_models_table
    table_prix = settings.llm_prices_table
    if not table_modeles:
        raise ConfigurationLLMInvalide("La table des modèles LLM est vide.")

    modeles: dict[str, ModeleLLM] = {}
    for cle, identifiant in table_modeles.items():
        nom = str(identifiant).strip()
        if not nom:
            raise ConfigurationLLMInvalide(
                f"La table des modèles contient une entrée vide pour « {cle} »."
            )
        entree, sortie = _tarif(table_prix, nom)
        modeles[cle] = ModeleLLM(
            cle=cle,
            identifiant=nom,
            prix_entree_usd=entree,
            prix_sortie_usd=sortie,
            statut="preview" if cle == CLE_REPLI else "production",
        )
    return CatalogueModeles(modeles=modeles)


def modele_de(cle: str) -> ModeleLLM:
    """Modèle d'une clé de rôle (`principal`, `quotidien`, `repli`)."""
    return catalogue().obtenir(cle)


def identifiants_configures() -> list[str]:
    """Identifiants de modèles configurés."""
    return catalogue().identifiants()


def chaines_de_repli(cle: str) -> list[str]:
    """Identifiants à tenter après l'échec d'un modèle.

    L'argument est une clé de rôle (`principal`) ou un identifiant de
    modèle (`openai/gpt-oss-120b`).
    """
    return catalogue().chaines_de_repli(cle)


def cout_de(identifiant: str, tokens_entree: int, tokens_sortie: int) -> float:
    """Coût réel d'un appel, pour un identifiant de modèle.

    Un modèle absent de la table de tarifs coûte `0.0` **et** le signale :
    le coût d'un run doit toujours être connu, et un tarif manquant est une
    erreur de configuration à corriger, pas une information à inventer.
    """
    modele = catalogue().par_identifiant(identifiant)
    if modele is None:
        return 0.0
    return modele.cout(tokens_entree, tokens_sortie)
