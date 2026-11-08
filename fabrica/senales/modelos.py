"""Tipos de las señales del mercado: lo que se recoge en bruto y lo que queda clasificado."""

import re
from dataclasses import dataclass
from datetime import datetime

TIPOS = ("aprendizaje", "necesidad", "queja", "tendencia")
TEXTO_GUARDADO_MAX = 500

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_MENCION = re.compile(r"(?<![\w@])@[\w.]{2,}")
_TELEFONO = re.compile(r"(?<!\d)(?:\+?\d[\d .-]{7,}\d)(?!\d)")


def limpiar_texto(texto: str) -> str:
    """Quita emails, @menciones y teléfonos y recorta: de un comentario ajeno solo interesa lo que dice."""
    t = _EMAIL.sub("[email]", texto)
    t = _MENCION.sub("@usuario", t)
    t = _TELEFONO.sub("[teléfono]", t)
    return t[:TEXTO_GUARDADO_MAX]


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
