"""Turno único de producción entre corridas.

Una corrida espera aprobación hasta 7 días dentro de su flujo, así que la cola no puede limitar la
concurrencia sin bloquear a las demás. Lo que sí se serializa es lo pesado (modelos, voz, ffmpeg):
quien produce toma este turno y lo suelta al empezar la espera de aprobación."""

import fcntl
import logging
import os
from collections.abc import Iterator
from contextlib import contextmanager

from fabrica.perfiles import ficha

log = logging.getLogger("fabrica.serie")
NOMBRE_CERROJO = ".produccion.lock"


@contextmanager
def produccion_en_serie() -> Iterator[None]:
    """Bloquea hasta tener el turno de producción; funciona entre hilos y entre procesos."""
    base = ficha.base()
    base.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(base / NOMBRE_CERROJO, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            log.info("Otra corrida está produciendo: espero mi turno")
            fcntl.flock(descriptor, fcntl.LOCK_EX)
        yield
    finally:
        os.close(descriptor)  # cerrar el descriptor suelta el cerrojo
