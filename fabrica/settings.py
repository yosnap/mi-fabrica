"""Configuración de la fábrica. Los secretos se leen del entorno o de ~/.config/mi-fabrica/env."""

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

FICHERO_USUARIO = Path.home() / ".config" / "mi-fabrica" / "env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=FICHERO_USUARIO, extra="ignore")

    # Pooler de Supabase en modo sesión (puerto 5432, IPv4). La conexión directa es solo IPv6 y el
    # modo transacción rompe DBOS.
    database_url: str = ""
    anthropic_api_key: str = ""
    telegram_bot_token: str = ""
    telegram_chat_id: int | None = None
    zona_horaria: str = "Europe/Madrid"
    cron_nocturno: str = "0 1 * * *"
    dias_caducidad_aprobacion: int = 7
    artefactos_dir: Path = Path("artefactos")


def cargar() -> Settings:
    return Settings()
