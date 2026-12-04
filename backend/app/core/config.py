"""Configuration lue depuis l'environnement (`.env` en développement)."""

from functools import lru_cache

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
    cors_origins: str = "http://localhost:4200"

    # Comptes de démonstration créés par le seed.
    seed_password: str = "Demo2026!"

    # Fenêtre d'analyse, en jours : au-delà, une observation collectée n'est
    # plus réexploitée par l'analyse des compétences.
    analysis_window_days: int = 30

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
