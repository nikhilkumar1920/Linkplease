from functools import lru_cache
from typing import Optional
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Application
    app_name: str = "dm-automation"
    app_env: str = "development"
    debug: bool = False
    secret_key: str = "changeme"

    # Database
    database_url: str = "postgresql+asyncpg://postgres:password@localhost:5432/dm_automation"
    database_url_sync: str = "postgresql+psycopg2://postgres:password@localhost:5432/dm_automation"

    # Redis
    redis_url: str = "redis://localhost:6379/0"

    # Celery
    celery_broker_url: str = "redis://localhost:6379/0"
    celery_result_backend: str = "redis://localhost:6379/1"

    # Webhook Security
    webhook_secret: str = "default-webhook-secret"

    # Pseudogram API
    pseudogram_api_url: str = "http://localhost:8001"
    pseudogram_api_key: str = ""

    # Meta App / Instagram Graph API Configuration
    meta_app_id: str = ""
    meta_app_secret: str = ""
    meta_redirect_uri: str = ""
    meta_webhook_verify_token: str = ""

    # Retry Configuration
    max_retry_attempts: int = 5
    retry_base_delay_seconds: int = 60

    # Logging
    log_level: str = "INFO"


@lru_cache()
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
