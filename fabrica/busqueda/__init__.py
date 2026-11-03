"""Búsqueda web detrás de una interfaz propia, para poder cambiar de buscador sin tocar las estaciones."""

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class Resultado:
    titulo: str
    url: str
    resumen: str
    antiguedad: str = ""


class Buscador(Protocol):
    def buscar(self, consulta: str, cuantos: int = 8) -> list[Resultado]: ...
