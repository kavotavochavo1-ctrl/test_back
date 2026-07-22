"""Конфигурация приложения. Все значения читаются из окружения / .env."""
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    # App
    app_name: str = "Backend Portfolio API"
    cors_origins: str = "*"  # список через запятую или "*"

    # AI (OpenRouter)
    openrouter_api_key: str = ""
    ai_model: str = "deepseek/deepseek-v4-flash"
    ai_base_url: str = "https://openrouter.ai/api/v1"
    ai_timeout: float = 20.0

    # Email (SMTP)
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = ""
    owner_email: str = ""
    smtp_use_tls: bool = True

    # Rate limiting
    rate_limit_max: int = 5
    rate_limit_window: int = 60  # секунд

    # Storage
    data_dir: str = "data"
    log_dir: str = "logs"

    @property
    def cors_origins_list(self) -> list[str]:
        v = (self.cors_origins or "").strip()
        if v in ("", "*"):
            return ["*"]
        return [o.strip() for o in v.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
