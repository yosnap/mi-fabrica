"""Caché corta de lecturas de la base y freno cuando falla, común a todas las páginas del panel.

Una base lenta hace que cada lectura tarde casi un minuto entre reintentos: tras un fallo, durante un rato
las demás lecturas fallan al momento en vez de colgar la página otra vez.
"""

import time
from collections.abc import Callable
from typing import Any

VIDA_LECTURA = 5.0
VIDA_FALLO = 30.0


class Lecturas:
    def __init__(self, reloj: Callable[[], float] = time.monotonic) -> None:
        self._reloj = reloj
        self._guardado: dict[Any, tuple[float, Any]] = {}
        self._caida: tuple[float, Exception] | None = None

    def obtener(self, clave: Any, leer: Callable[[], Any]) -> Any:
        ahora = self._reloj()
        if self._caida is not None:
            hasta, error = self._caida
            if ahora < hasta:
                raise error
            self._caida = None
        dato = self._guardado.get(clave)
        if dato is not None and ahora < dato[0]:
            return dato[1]
        try:
            valor = leer()
        except Exception as e:
            self._caida = (ahora + VIDA_FALLO, e)
            raise
        self._guardado[clave] = (ahora + VIDA_LECTURA, valor)
        return valor

    def invalidar(self) -> None:
        self._guardado.clear()
