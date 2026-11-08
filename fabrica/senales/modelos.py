"""Tipos de las señales del mercado: lo que se recoge en bruto y lo que queda clasificado."""

from dataclasses import dataclass
from datetime import datetime

TIPOS = ("aprendizaje", "necesidad", "queja", "tendencia")


@dataclass(frozen=True)
class Bruta:
    """Texto público recogido de una fuente, sin clasificar. No lleva autor a propósito."""

    fuente: str
    id_externo: str
    url: str
    texto: str
    origen: str = ""
    publicado: datetime | None = None


@dataclass(frozen=True)
class Senal:
    bruta: Bruta
    tipo: str
    tema: str


@dataclass(frozen=True)
class SenalRef:
    id: int
    fuente: str
    tipo: str
    tema: str
    texto: str
    url: str
