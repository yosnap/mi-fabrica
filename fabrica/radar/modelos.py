"""Tipos del radar: el juicio que pide al modelo y las filas que lee de la base."""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, Field

MOTIVO_MAX = 300


class Juicio(BaseModel):
    """Respuesta estructurada del modelo para una pieza."""

    puntuacion: int = Field(ge=0, le=10, description="Nota de 0 a 10 según los criterios dados.")
    categoria: str = Field(min_length=1, description="Una de las categorías permitidas.")
    motivo: str = Field(
        min_length=1, max_length=MOTIVO_MAX, description="Motivo de la nota en una frase."
    )


@dataclass(frozen=True)
class PiezaPendiente:
    """Pieza vigilada de la semana que aún no tiene juicio."""

    pieza_id: int
    competidor: str
    titulo: str
    url: str
    publicado: datetime | None
    vistas: int | None
    likes: int | None
    comentarios: int | None
    # Vacía en las piezas guardadas antes de leer las descripciones.
    descripcion: str = ""


@dataclass(frozen=True)
class JuicioGuardado:
    pieza_id: int
    competidor: str
    titulo: str
    url: str
    puntuacion: int
    categoria: str
    motivo: str
    coste_usd: Decimal | None = None
