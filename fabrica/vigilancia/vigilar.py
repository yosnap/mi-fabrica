"""Vigila a los competidores aprobados: guarda sus piezas recientes con las métricas del momento."""

import logging
from collections.abc import Callable
from dataclasses import dataclass, field

from fabrica.vigilancia import repositorio as repo
from fabrica.vigilancia.modelos import ErrorFuente, Pieza

log = logging.getLogger("fabrica.vigilar")

Obtener = Callable[[str], list[Pieza]]


@dataclass
class ResultadoVigilancia:
    competidores: int = 0
    piezas: int = 0
    fallos: list[str] = field(default_factory=list)


# Cuentas que ya se descubren y se aprueban, pero cuyas publicaciones aún no se leen (necesitan sesión).
SIN_LECTURA_AUN = {"x", "instagram"}


def vigilar(fuentes: dict[str, Obtener]) -> ResultadoVigilancia:
    """Recorre los aprobados. Cada uno falla por separado: un error se anota y se sigue.

    `fuentes` asocia plataforma con la función que devuelve las piezas recientes de un identificador;
    los competidores de una plataforma sin función (por ejemplo, sin clave) se anotan como fallo.
    """
    res = ResultadoVigilancia()
    for c in repo.por_estado("aprobado"):
        obtener = fuentes.get(c.plataforma)
        if obtener is None and c.plataforma in SIN_LECTURA_AUN:
            continue
        if obtener is None:
            res.fallos.append(f"{c.nombre}: la fuente {c.plataforma} no está disponible")
            continue
        try:
            piezas = obtener(c.identificador)
            res.piezas += repo.guardar_piezas(c.id, piezas)
            res.competidores += 1
        except Exception as e:  # noqa: BLE001 - un competidor roto no impide vigilar a los demás
            # Un error de una fuente trae su propio mensaje sin datos sensibles; de cualquier otro solo el tipo.
            motivo = str(e) if isinstance(e, ErrorFuente) else type(e).__name__
            res.fallos.append(f"{c.nombre}: {motivo}")
            log.warning("No se pudo vigilar a %s: %s", c.nombre, motivo)
    return res
