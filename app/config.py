"""Configuración del servicio: todo sale de variables de entorno o de un archivo .env."""

from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Valores configurables; los nombres coinciden con `.env.example`."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    extractor: Literal["llm", "fake"] = "llm"
    anthropic_api_key: str = ""
    extractor_model: str = "claude-sonnet-5-5"
    ai_timeout_s: float = 60.0
    ai_max_retries: int = 1
    database_path: str = "data/extracciones.db"
    max_upload_mb: int = 10
    fetch_timeout_s: float = 15.0
