"""Configuration lue depuis l'environnement (`.env` en développement)."""

import json
from functools import lru_cache
from typing import Any

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "development"

    # PostgreSQL local (installation portable ou service Windows).
    database_url: str = "postgresql+psycopg://workadapt:workadapt_dev@localhost:5433/workadapt"
    test_database_url: str = (
        "postgresql+psycopg://workadapt:workadapt_dev@localhost:5433/workadapt_test"
    )

    # Authentification.
    jwt_secret: str = "dev-only-secret-workadapt-local-2026-change-me"
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = 15
    refresh_token_days: int = 30

    # Frontend Angular.
    #
    # En production, cette liste doit être **explicite** : une origine
    # locale (`localhost`) n'est pas acceptable, et la garde de démarrage
    # refuse de lancer le service dans ce cas.
    cors_origins: str = "http://localhost:4200"

    # Comptes de démonstration créés par le seed.
    seed_password: str = "Demo2026!"

    # Fenêtre d'analyse, en jours : au-delà, une observation collectée n'est
    # plus réexploitée par l'analyse des compétences.
    analysis_window_days: int = 30

    # ------------------------------------------------------------------ *
    # Collecteur ActivityWatch
    # ------------------------------------------------------------------ *
    #
    # Le collecteur vit côté serveur : il lit l'API locale ActivityWatch du
    # poste et transmet les relevés à l'ingestion existante. L'interface ne
    # fait que démarrer, arrêter et afficher l'état. Aucun script ni fichier
    # JSON n'est demandé au collaborateur.

    #: Racine de l'API ActivityWatch (surchargeable par ACTIVITYWATCH_API_URL).
    activitywatch_api_url: str = "http://localhost:5600/api/0"

    #: Délai avant de considérer un événement ActivityWatch comme finalisé.
    collector_finalization_delay_s: float = 20.0

    #: Intervalle minimal entre deux synchronisations d'un même collaborateur.
    collector_sync_interval_s: float = 10.0

    #: Délai d'attente maximal d'une requête à ActivityWatch, en secondes.
    collector_http_timeout_s: float = 3.0

    # ------------------------------------------------------------------ *
    # Fournisseur LLM — Groq, unique fournisseur du V1
    # ------------------------------------------------------------------ #
    #
    # La clé ne vit que dans l'environnement du backend : elle n'est jamais
    # exposée à l'interface, et aucun code ne la journalise.

    #: Clé API Groq. Vide en mode dégradé : aucun appel sortant n'est alors
    #: tenté, et l'interface annonce « génération IA temporairement
    #: indisponible ».
    groq_api_key: str = ""

    #: Racine de l'API compatible OpenAI de Groq.
    llm_base_url: str = "https://api.groq.com/openai/v1"

    #: Table des modèles, en configuration et jamais figée dans le code.
    #: Clé → identifiant Groq. Un modèle retiré du palier gratuit se
    #: remplace ici, sans toucher au code métier.
    llm_models: str = (
        '{"principal": "openai/gpt-oss-120b", '
        '"quotidien": "openai/gpt-oss-20b", '
        '"repli": "qwen/qwen3.8-27b"}'
    )

    #: Tarifs par modèle, en dollars US par million de tokens.
    #: Ils alimentent le coût réel de chaque run ; aucun coût n'est estimé
    #: à la louche.
    llm_prices: str = (
        '{"openai/gpt-oss-120b": {"entree": 0.33, "sortie": 0.71}, '
        '"openai/gpt-oss-20b": {"entree": 0.17, "sortie": 0.36}, '
        '"qwen/qwen3.8-27b": {"entree": 0.80, "sortie": 4.00}}'
    )

    #: Délai d'attente d'un appel, en secondes.
    llm_timeout_s: float = 30.0

    #: Effort de raisonnement, par modèle, en configuration et jamais figé
    #: dans le code.
    #:
    #: Les modèles de raisonnement (`gpt-oss`) **consomment le budget de
    #: tokens de sortie** avant de produire leur réponse : à effort
    #: « medium », un lot pédagogique peut être entièrement consommé par le
    #: raisonnement, et la réponse arrive tronquée — ou pas du tout. Le
    #: paramètre est donc piloté **par modèle** : un modèle qui ne le
    #: supporte pas ne le reçoit pas, et un modèle qui le supporte peut
    #: être réglé à « low » quand la production est **structurée**.
    #:
    #: Un modèle absent de la table ne reçoit aucun paramètre.
    llm_reasoning_effort: str = (
        '{"openai/gpt-oss-120b": "low", "openai/gpt-oss-20b": "low"}'
    )

    #: Nombre de tentatives **supplémentaires** après un échec réseau ou un
    #: 5xx. Le quota (429) est traité à part : il n'est jamais rejoué en
    #: boucle, il met le job en attente.
    llm_max_retries: int = 2

    #: Quotas quotidiens de l'organisation sur le palier gratuit.
    #: Mesurés sur l'API Groq le 11/12/2026 : 1 000 requêtes et 200 000
    #: tokens par jour, 8 000 tokens par minute.
    llm_daily_request_budget: int = 1000
    llm_daily_token_budget: int = 200_000
    llm_minute_token_budget: int = 8_000
    llm_daily_cost_budget_usd: float = 1.0

    #: Quota quotidien **par collaborateur**.
    #:
    #: Le quota de l'organisation protège le compte Groq. Celui-ci protège
    #: l'entreprise d'un seul collaborateur : sans plafond individuel, une
    #: analyse quotidienne répétée sur un effectif important consommerait
    #: pour elle seule tout le budget de l'organisation, et les autres
    #: collaborateurs n'auraient plus rien.
    #:
    #: Un travail qui ne vise aucun collaborateur en particulier — une
    #: passe de veille, par exemple — n'est **pas** soumis à ce plafond :
    #: il ne porte pas la donnée d'une personne. Le quota de l'organisation
    #: s'applique seul.
    llm_daily_request_budget_per_employee: int = 40
    llm_daily_token_budget_per_employee: int = 40_000

    #: Le worker **sérialise** ses appels : un seul appel LLM à la fois,
    #: pour ne jamais dépasser le plafond de tokens par minute.
    llm_max_concurrency: int = 1

    #: Circuit breaker : nombre d'échecs consécutifs qui ouvrent le
    #: circuit, et durée d'ouverture en secondes.
    llm_breaker_failures: int = 5
    llm_breaker_open_s: float = 60.0

    #: Interdiction d'envoyer des données réelles tant que la
    #: rétention zéro (ZDR) du compte Groq n'est pas prouvée. Tant que ce
    #: drapeau est levé, les agents ne reçoivent que des contenus de test
    #: synthétiques : le flux de données réelles reste bloqué.
    llm_allow_real_data: bool = False

    #: Organisations dont les données sont **explicitement synthétiques**.
    #:
    #: Cette liste est la seule porte d'entrée du chemin « charge utile
    #: synthétique » : une analyse quotidienne déclarée synthétique n'est
    #: acceptée que si l'organisation courante figure dans cette liste.
    #: Sans elle, un appel de preuve pourrait contourner le garde-fou du
    #: fournisseur en contournant aussi l'exigence de ZDR.
    llm_synthetic_organization_slugs: str = ""

    # ------------------------------------------------------------------ *
    # Veille technologique — recherche web
    # ------------------------------------------------------------------ #
    #
    # Deux fournisseurs, dans un ordre fixe : Brave Search API d'abord,
    # Tavily en repli. Le fournisseur `browser_search` de Groq (Exa) est
    # **exclu** du V1 : il ajouterait un tiers et un transfert de plus.
    #
    # Sans clé, la recherche web n'est pas disponible : la veille le dit,
    # et les autres sources — le signal local observé par le collecteur —
    # continuent de fonctionner.

    #: Clé API Brave Search. Vide : fournisseur indisponible.
    brave_api_key: str = ""

    #: Racine de l'API Brave Search.
    brave_base_url: str = "https://api.search.brave.com/res/v1/web/search"

    #: Clé API Tavily. Vide : fournisseur indisponible.
    tavily_api_key: str = ""

    #: Racine de l'API Tavily.
    tavily_base_url: str = "https://api.tavily.com/search"

    #: Budget de requêtes web **mensuel** de l'organisation. Le compteur est
    #: durable : il est lu dans les exécutions de recherche enregistrées.
    web_monthly_request_budget: int = 100

    #: Budget de requêtes web **quotidien** de l'organisation. Le palier
    #: gratuit est dimensionné pour 100 requêtes de génération par jour ;
    #: la recherche web est bien plus rare, mais elle est plafonnée aussi.
    web_daily_request_budget: int = 20

    #: Nombre de résultats conservés par requête.
    web_results_per_query: int = 5

    #: Âge maximal d'une source web retenue, en jours.
    web_max_source_age_days: int = 365

    #: Délai d'attente d'une recherche, en secondes.
    web_timeout_s: float = 15.0

    #: Nombre maximal de candidats traités dans **un** lot d'agent.
    watch_batch_size: int = 15

    #: Nombre maximal de requêtes web émises lors d'une passe de veille.
    watch_max_queries_per_run: int = 5

    # ------------------------------------------------------------------ *
    # Session et sécurité de production
    # ------------------------------------------------------------------ *
    #
    # La session est ouverte de deux façons, et le mode est **explicite** :
    #
    # - `bearer` — les jetons sont renvoyés dans le corps de la réponse. C'est
    #   le mode de développement : les tests, la ligne de commande et le
    #   collecteur utilisent l'en-tête `Authorization`.
    # - `cookie` — la session vit dans des cookies `httpOnly` posés par le
    #   serveur. Le navigateur ne détient aucun jeton, et rien n'est écrit
    #   dans son stockage local. C'est le mode attendu en production, et le
    #   seul que la garde de démarrage accepte hors développement.
    auth_mode: str = "bearer"

    #: Longueur minimale du secret de signature des jetons, en production.
    jwt_secret_min_length: int = 32

    # ------------------------------------------------------------------ *
    # Limitation de débit de l'API
    # ------------------------------------------------------------------ *
    #
    # Les plafonds sont **durels** et comptés en base : un redémarrage du
    # service ne les remet pas à zéro, et un attaquant ne peut pas les
    # contourner en changeant d'instance.
    #
    # Deux périmètres coexistent :
    #
    # - par **adresse IP** — elle s'applique avant toute session, donc aux
    #   tentatives de connexion, quand aucun compte n'est encore connu ;
    # - par **utilisateur** — elle s'applique à la session établie, et
    #   borne la part de service qu'une personne peut consommer.

    #: Nombre de requêtes autorisées par minute et par adresse IP.
    rate_limit_ip_per_minute: int = 60

    #: Nombre de tentatives de connexion autorisées par minute et par
    #: adresse IP. Plus strict : une connexion est un essai de mot de passe.
    rate_limit_ip_auth_per_minute: int = 10

    #: Nombre de requêtes autorisées par minute et par utilisateur.
    rate_limit_user_per_minute: int = 240

    #: Nombre de requêtes autorisées par jour et par utilisateur.
    rate_limit_user_per_day: int = 5_000

    #: Durée de conservation des compteurs de débit, en jours. Au-delà, la
    #: ligne ne sert plus à rien : elle est purgée.
    rate_limit_counter_retention_days: int = 7

    # ------------------------------------------------------------------ *
    # Conservation des données
    # ------------------------------------------------------------------ *
    #
    # Les durées sont annoncées dans `POLITIQUE_DE_CONSERVATION.md` et
    # appliquées chaque jour par le worker. Elles sont **paramétrables** :
    # c'est l'exploitant qui décide, et le code ne tranche pas.
    #
    # Seules les données **brutes** sont concernées. Ce qui porte une
    # preuve — niveaux vérifiés, historique de formation et d'évaluation,
    # certificats, journal d'audit — n'est jamais effacé automatiquement.

    #: Durée de conservation des faits bruts de collecte, en jours.
    retention_collecte_jours: int = 30

    #: Durée de conservation des productions d'agents, en jours.
    #:
    #: Les **traces** d'exécution (modèle, empreintes, tokens, coût,
    #: latence) sont conservées au-delà : elles ne contiennent aucune donnée
    #: personnelle et elles portent le registre des usages exigé par le
    #: règlement européen sur l'intelligence artificielle.
    retention_agents_jours: int = 365

    #: Durée de conservation des jetons de session révoqués, en jours.
    retention_jetons_jours: int = 30

    # ------------------------------------------------------------------ *
    # Double authentification (TOTP)
    # ------------------------------------------------------------------ *
    #
    # Les rôles dont le second facteur est **exigé**. La liste est vide
    # par défaut : la double authentification est une décision
    # d'exploitation, pas une surprise. Mais un déploiement en production
    # **refuse de démarrer** si elle ne couvre pas l'administrateur et les
    # ressources humaines : ces rôles décident, et une décision ne se
    # prend pas derrière un seul mot de passe.
    mfa_required_roles: str = ""

    #: Clé de chiffrement du secret TOTP (clé Fernet).
    #:
    #: Vide : la clé est dérivée du secret de signature. C'est acceptable
    #: en développement ; en production, une clé dédiée est recommandée,
    #: parce qu'elle survit à une rotation du secret JWT.
    mfa_encryption_key: str = ""

    #: Durée de validité du défi de double authentification, en minutes.
    #: Le défi ne porte aucun secret : il ne fait qu'identifier le compte
    #: à vérifier, et expire vite.
    mfa_challenge_minutes: int = 5

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def mfa_required_role_list(self) -> list[str]:
        """Rôles dont le second facteur est exigé."""
        return [role.strip().upper() for role in self.mfa_required_roles.split(",") if role.strip()]

    @property
    def llm_synthetic_organization_list(self) -> list[str]:
        """Slugs des organisations explicitement synthétiques."""
        return [
            slug.strip().lower()
            for slug in self.llm_synthetic_organization_slugs.split(",")
            if slug.strip()
        ]

    @property
    def llm_models_table(self) -> dict[str, str]:
        """Table des modèles : clé de rôle → identifiant Groq."""
        return _table_json(self.llm_models, "LLM_MODELS")

    @property
    def llm_prices_table(self) -> dict[str, dict[str, float]]:
        """Tarifs par modèle, en dollars US par million de tokens."""
        return _table_json(self.llm_prices, "LLM_PRICES")

    @property
    def llm_reasoning_effort_table(self) -> dict[str, str]:
        """Effort de raisonnement par modèle : identifiant → effort."""
        return _table_json(self.llm_reasoning_effort, "LLM_REASONING_EFFORT")

    @property
    def llm_configure(self) -> bool:
        """Vrai si une clé Groq est disponible."""
        return bool(self.groq_api_key.strip())


def _table_json(brut: str, nom: str) -> dict[str, Any]:
    """Lit une table JSON de configuration, sans jamais échouer en silence."""
    try:
        valeur = json.loads(brut)
    except json.JSONDecodeError as erreur:
        raise ValueError(f"La configuration {nom} n'est pas un JSON valide.") from erreur
    if not isinstance(valeur, dict):
        raise ValueError(f"La configuration {nom} doit être un objet JSON.")
    return valeur


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
