"""Arranque del panel en un hilo del proceso `servir`. Un fallo del panel no tumba la fábrica."""

import logging
import threading

import uvicorn

from fabrica.panel.app import crear_app
from fabrica.settings import Settings

log = logging.getLogger("fabrica.panel")
DIRECCION = "127.0.0.1"


def url(a: Settings) -> str:
    return f"http://{DIRECCION}:{a.puerto_panel}"


def arrancar_en_hilo(a: Settings) -> uvicorn.Server | None:
    """Levanta el panel solo en localhost y en el puerto fijo; devuelve el servidor para poder pararlo."""
    if not a.panel_activo:
        return None
    config = uvicorn.Config(
        crear_app(), host=DIRECCION, port=a.puerto_panel, log_level="warning", access_log=False
    )
    servidor = uvicorn.Server(config)

    def correr() -> None:
        try:
            servidor.run()
        except BaseException:
            log.exception("El panel se ha parado (¿puerto %s ocupado?)", a.puerto_panel)

    threading.Thread(target=correr, name="panel", daemon=True).start()
    log.info("Panel en %s", url(a))
    return servidor
