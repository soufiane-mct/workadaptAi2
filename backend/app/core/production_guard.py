"""Garde de démarrage : ce qu'un déploiement en production ne peut pas ignorer.

Un serveur mal configuré n'est pas « presque sûr » : il est **faux**. Un
secret de signature laissé à sa valeur de développement permet à quiconque
de forger un jeton administrateur ; une clé Groq absente fait croire que
les agents fonctionnent ; une origine `localhost` ouverte laisse appeler
l'API depuis n'importe quelle page web.

Le service refuse donc de **démarrer** en production si l'une de ces
conditions est remplie. Le refus est explicite, en français, et énumère
**toutes** les anomalies d'un coup : l'exploitant n'a pas à les découvrir
une par une.

En développement, aucune de ces vérifications ne bloque : le poste du
développeur doit pouvoir démarrer avec la configuration par défaut.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from cryptography.fernet import Fernet

from app.core.config import Settings, settings

journal = logging.getLogger("workadapt.config")

#: Secrets et valeurs de développement qui n'ont aucun droit en production.
SECRET_DEVELOPPEMENT = "dev-only-secret-workadapt-local-2026-change-me"

#: Mot de passe du seed de démonstration.
MOT_DE_PASSE_DEMO = "Demo2026!"


def _cle_fernet_valide(cle: str) -> bool:
    """Vrai si la clé fournie est une clé de chiffrement exploitable.

    Une clé de chiffrement mal formée ne se remarque qu'au **premier
    enrôlement**, ce qui est le pire moment : elle doit être refusée au
    démarrage.
    """
    try:
        Fernet(cle)
    except (ValueError, TypeError):
        return False
    return True


class ConfigurationInvalide(Exception):
    """La configuration interdit un démarrage en production."""

    def __init__(self, anomalies: list[str]) -> None:
        self.anomalies = anomalies
        detail = "\n".join(f"- {anomalie}" for anomalie in anomalies)
        super().__init__(
            "Configuration de production refusée :\n"
            f"{detail}\n\n"
            "Corrigez la configuration (variables d'environnement ou fichier .env) "
            "puis relancez le service."
        )


@dataclass(frozen=True)
class Verdict:
    """Verdict de la garde de démarrage."""

    anomalies: list[str]
    avertissements: list[str]

    @property
    def bloquant(self) -> bool:
        return bool(self.anomalies)


def analyser(configuration: Settings | None = None) -> Verdict:
    """Analyse la configuration sans rien bloquer.

    Les anomalies bloquantes sont séparées des avertissements : une
    rétention zéro (ZDR) non prouvée n'empêche pas de démarrer — elle
    empêche seulement d'envoyer des données réelles — et le serveur doit
    pouvoir tourner pour que l'exploitant finisse la mise en conformité.
    """
    config = configuration or settings
    anomalies: list[str] = []
    avertissements: list[str] = []

    if config.app_env != "production":
        return Verdict(anomalies=anomalies, avertissements=avertissements)

    secret = config.jwt_secret.strip()
    if not secret:
        anomalies.append("Le secret de signature des jetons (JWT_SECRET) est absent.")
    elif secret == SECRET_DEVELOPPEMENT:
        anomalies.append(
            "Le secret de signature des jetons est encore celui de développement : "
            "il est public, et permet de forger un jeton administrateur."
        )
    elif len(secret) < config.jwt_secret_min_length:
        anomalies.append(
            f"Le secret de signature des jetons est trop court "
            f"({len(secret)} caractères, minimum {config.jwt_secret_min_length})."
        )

    if config.auth_mode != "cookie":
        anomalies.append(
            "La session doit reposer sur des cookies httpOnly en production "
            "(AUTH_MODE=cookie) : des jetons lisibles par le navigateur "
            "exposent la session."
        )

    if not config.groq_api_key.strip():
        anomalies.append(
            "La clé du fournisseur IA (GROQ_API_KEY) est absente : les agents "
            "ne peuvent pas fonctionner, et le produit doit le signaler."
        )

    origines = config.cors_origin_list
    if not origines:
        anomalies.append(
            "Aucune origine n'est déclarée pour CORS (CORS_ORIGINS) : "
            "l'interface déployée ne pourra pas appeler l'API."
        )
    elif any("localhost" in origine or "127.0.0.1" in origine for origine in origines):
        anomalies.append(
            "CORS_ORIGINS contient une origine locale : le déploiement doit "
            "déclarer le domaine réel de l'interface."
        )

    if config.seed_password == MOT_DE_PASSE_DEMO:
        anomalies.append(
            "Le mot de passe des comptes de démonstration est encore celui de "
            "la documentation (SEED_PASSWORD) : il est public."
        )

    roles_exiges = config.mfa_required_role_list
    roles_manquants = [role for role in ("ADMIN", "RH") if role not in roles_exiges]
    if roles_manquants:
        anomalies.append(
            "La double authentification n'est pas exigée pour le(s) rôle(s) "
            f"{', '.join(roles_manquants)} (MFA_REQUIRED_ROLES) : ces rôles "
            "décident, et une décision ne se prend pas derrière un seul mot "
            "de passe."
        )

    cle_mfa = config.mfa_encryption_key.strip()
    if cle_mfa and not _cle_fernet_valide(cle_mfa):
        anomalies.append(
            "La clé de chiffrement des secrets de double authentification "
            "(MFA_ENCRYPTION_KEY) n'est pas une clé valide : elle doit "
            "faire 32 octets encodés en base64 URL-safe."
        )

    if not config.llm_allow_real_data:
        avertissements.append(
            "Les données réelles ne sont pas envoyées au fournisseur IA : "
            "la rétention zéro (ZDR) du compte n'est pas prouvée. "
            "Les agents ne travaillent que sur des organisations synthétiques."
        )

    if config.llm_synthetic_organization_list and not config.llm_allow_real_data:
        avertissements.append(
            "Des organisations synthétiques sont déclarées : vérifiez que "
            "c'est un choix de recette et non une installation en production."
        )

    return Verdict(anomalies=anomalies, avertissements=avertissements)


def verifier(configuration: Settings | None = None) -> Verdict:
    """Analyse la configuration et **refuse** de démarrer si besoin.

    Les avertissements sont journalisés : ils n'empêchent pas le service
    de tourner, mais ils doivent être visibles.
    """
    verdict = analyser(configuration)
    for avertissement in verdict.avertissements:
        journal.warning("configuration : %s", avertissement)
    if verdict.bloquant:
        raise ConfigurationInvalide(verdict.anomalies)
    return verdict
