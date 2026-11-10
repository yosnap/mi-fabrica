"""Tareas largas que lanza el panel (p. ej. la revisión de competidores): una a la vez, en segundo plano."""

import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

log = logging.getLogger("fabrica.panel")


@dataclass
class Resultado:
    nombre: str
    texto: str
    fallo: bool
    terminada: datetime


class Tareas:
    def __init__(self) -> None:
        self._cerrojo = threading.Lock()
        self._en_curso: str | None = None
        self._ultimo: Resultado | None = None

    @property
    def en_curso(self) -> str | None:
        return self._en_curso

    @property
    def ultimo(self) -> Resultado | None:
        return self._ultimo

    def lanzar(self, nombre: str, trabajo: Callable[[], str]) -> bool:
        """Arranca el trabajo en un hilo. False si ya hay una tarea en marcha."""
        with self._cerrojo:
            if self._en_curso is not None:
                return False
            self._en_curso = nombre

        def correr() -> None:
            try:
                texto, fallo = trabajo(), False
            except Exception as e:
                log.exception("Falló la tarea %s", nombre)
                texto, fallo = f"Falló: {type(e).__name__}", True
            with self._cerrojo:
                self._ultimo = Resultado(nombre, texto, fallo, datetime.now())
                self._en_curso = None

        threading.Thread(target=correr, name=f"panel-{nombre}", daemon=True).start()
        return True
