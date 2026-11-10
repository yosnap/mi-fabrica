"""Arranque del panel en un hilo del proceso `servir`. Un fallo del panel no tumba la fábrica."""

import logging
import socket
import threading

import uvicorn

from fabrica.panel.app import crear_app
from fabrica.settings import Settings

log = logging.getLogger("fabrica.panel")
DIRECCION = "127.0.0.1"


def url(a: Settings) -> str:
    return f"http://{DIRECCION}:{a.puerto_panel}"


def _puerto_libre(puerto: int) -> bool:
    """¿Se puede escuchar en el puerto? Con SO_REUSEADDR como uvicorn: sin él, las conexiones que deja el
    proceso anterior al reiniciar el servicio hacen creer que el puerto sigue ocupado."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind((DIRECCION, puerto))
        except OSError:
            return False
    return True


def arrancar_en_hilo(a: Settings) -> uvicorn.Server | None:
    """Levanta el panel solo en localhost y en el puerto fijo.

    Devuelve el servidor para poder pararlo, o `None` si está desactivado o no pudo arrancar:
    un fallo del panel nunca debe tumbar la fábrica.
    """
    if not a.panel_activo:
        return None
    if not _puerto_libre(a.puerto_panel):
        log.error("El panel no arranca: el puerto %s está ocupado", a.puerto_panel)
        return None
    try:
        config = uvicorn.Config(
            crear_app(), host=DIRECCION, port=a.puerto_panel, log_level="warning", access_log=False
        )
    except Exception:
        log.exception("El panel no arranca: no se pudo construir la aplicación")
        return None
    servidor = uvicorn.Server(config)

    def correr() -> None:
        try:
            servidor.run()
        except BaseException:
            log.exception("El panel se ha parado")

    threading.Thread(target=correr, name="panel", daemon=True).start()
    log.info("Panel en %s", url(a))
    return servidor
