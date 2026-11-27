"""Tipos comunes a todas las fuentes de vigilancia."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from functools import wraps
from typing import Any


class ErrorFuente(RuntimeError):
    """Una fuente no ha respondido o ha respondido algo inservible. Nunca incluye URLs con claves."""


def parseo_seguro(f: Callable[..., Any]) -> Callable[..., Any]:
    """Una respuesta con campos que faltan o de otro tipo es un fallo de la fuente, no un error del programa."""

    @wraps(f)
    def interior(*args: Any, **kwargs: Any) -> Any:
        try:
            return f(*args, **kwargs)
        except (KeyError, TypeError, ValueError, AttributeError) as e:
            raise ErrorFuente(
                f"{f.__qualname__}: respuesta inesperada ({type(e).__name__})"
            ) from None

    return interior


@dataclass(frozen=True)
class Candidato:
    plataforma: str
    identificador: str
    nombre: str
    url: str
    descripcion: str = ""
    seguidores: int | None = None


@dataclass(frozen=True)
class Pieza:
    plataforma: str
    id_externo: str
    url: str
    titulo: str
    publicado: datetime | None = None
    vistas: int | None = None
    likes: int | None = None
    comentarios: int | None = None
    descripcion: str = ""


@dataclass(frozen=True)
class Competidor:
    id: int
    plataforma: str
    identificador: str
    nombre: str
    url: str
