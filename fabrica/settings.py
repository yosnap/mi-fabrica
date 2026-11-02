"""Configuración de la fábrica. Los secretos se leen del entorno o de ~/.config/mi-fabrica/env."""

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

FICHERO_USUARIO = Path.home() / ".config" / "mi-fabrica" / "env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=FICHERO_USUARIO, extra="ignore")

    # Conexión directa a Postgres (puerto 5432, modo sesión). No usar el pooler en modo transacción.
    database_url: str = ""
    anthropic_api_key: str = ""
    zona_horaria: str = "Europe/Madrid"
    artefactos_dir: Path = Path("artefactos")


def cargar() -> Settings:
    return Settings()
