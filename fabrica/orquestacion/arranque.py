"""Arranque de DBOS compartido por el servidor y las pruebas."""

from dbos import DBOS, DBOSConfig

from fabrica.settings import cargar

# El pooler de Supabase en modo sesión admite 15 conexiones en total; DBOS pide 20 por defecto.
POOL_DBOS = 4
# DBOS ata cada flujo a una versión de la aplicación. Con la versión automática (hash del código),
# cualquier cambio dejaría huérfanos los flujos que esperan aprobación hasta 7 días. Se fija a mano:
# súbela si cambias, añades, quitas o reordenas pasos anteriores a la espera de aprobación (los que
# se añadan después de ella no rompen las corridas que esperan). La versión 3 añadió el reel antes
# de la espera. Las corridas pendientes de la versión anterior no se recuperan con la nueva: revisa
# que no haya ninguna esperando antes de subirla. La versión 5 añadió el paso que lee el interruptor
# de los shorts en el flujo del vídeo largo. La versión 6 añadió el estudio de la competencia antes
# del guion.
VERSION_FLUJO = "6"


def iniciar_dbos() -> None:
    url = cargar().database_url
    if not url:
        raise RuntimeError("Falta DATABASE_URL en el entorno o en ~/.config/mi-fabrica/env")
    config: DBOSConfig = {
        "name": "mi-fabrica",
        "system_database_url": url,
        "sys_db_pool_size": POOL_DBOS,
        "application_version": VERSION_FLUJO,
    }
    DBOS(config=config)
    DBOS.launch()
