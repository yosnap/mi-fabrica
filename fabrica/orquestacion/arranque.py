"""Arranque de DBOS compartido por el servidor y las pruebas."""

from dbos import DBOS, DBOSConfig

from fabrica.settings import cargar


def iniciar_dbos() -> None:
    url = cargar().database_url
    if not url:
        raise RuntimeError("Falta DATABASE_URL en el entorno o en ~/.config/mi-fabrica/env")
    config: DBOSConfig = {"name": "mi-fabrica", "system_database_url": url}
    DBOS(config=config)
    DBOS.launch()
