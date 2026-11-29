"""Registro del consumo de modelos: precios, atribución a corrida y estación, y persistencia.

Cada perfil puede fijar en su ficha un tope de gasto diario (`tope_diario_usd`): al alcanzarlo,
`comprobar_tope` corta las llamadas a modelos de ese perfil hasta el día siguiente.
"""

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from decimal import Decimal

log = logging.getLogger("fabrica.consumo")

# USD por millón de tokens (entrada, salida). Los tokens de razonamiento cuentan como salida.
# Revisar con la factura de OpenRouter: son valores razonables, no confirmados.
# Un modelo que no aparezca aquí se registra con coste null. El proveedor claude_sdk anota como
# `suscripcion/{modelo}` con un coste estimado a precio de API (el que informa el CLI o, si falta,
# tokens por esta misma tabla): la suscripción no cobra por llamada, pero el tope diario necesita
# una medida.
_OPUS = (Decimal(5), Decimal(25))
_SONNET = (Decimal(3), Decimal(15))
_HAIKU = (Decimal(1), Decimal(5))
PRECIOS_USD_POR_MILLON: dict[str, tuple[Decimal, Decimal]] = {
    # Gemini 4 Argon a través de KIE (precio promocional de KIE hasta el 30-11-2026).
    "gemini-4-argon-openai": (Decimal("0.80"), Decimal("4.00")),
    # GPT 6.1 a través de KIE (70 % por debajo del precio oficial).
    "gpt-6-1-terra": (Decimal("0.30"), Decimal("1.50")),
    "gpt-6-1-sol": (Decimal("0.60"), Decimal("3.00")),
    "claude-opus-5-5": _OPUS,
    "anthropic/claude-opus-5.5": _OPUS,
    "claude-sonnet-5-5": _SONNET,
    "anthropic/claude-sonnet-5.5": _SONNET,
    "claude-haiku-5-5": _HAIKU,
    "anthropic/claude-haiku-5.5": _HAIKU,
}

_UN_MILLON = Decimal(1_000_000)

# Estación de las llamadas hechas fuera de una corrida (p. ej. desde el panel o a mano).
FUERA_DE_CORRIDA = "fuera_de_corrida"

# (run_id, estacion) de la llamada en curso. Lo fija el paso del flujo; las estaciones y los
# clientes no necesitan saber nada de la corrida. Fuera de una corrida run_id es None.
_contexto: ContextVar[tuple[str | None, str] | None] = ContextVar("consumo_contexto", default=None)


def calcular_coste(
    modelo: str, tokens_entrada: int | None, tokens_salida: int | None
) -> Decimal | None:
    """Coste en USD, o None si falta el precio del modelo o el uso de la llamada."""
    precio = PRECIOS_USD_POR_MILLON.get(modelo)
    if precio is None or tokens_entrada is None or tokens_salida is None:
        return None
    return (tokens_entrada * precio[0] + tokens_salida * precio[1]) / _UN_MILLON


def formatear_usd(importe: Decimal | float) -> str:
    return f"{Decimal(importe):.4f} USD"


@contextmanager
def atribuir(run_id: str | None, estacion: str) -> Iterator[None]:
    """Las llamadas dentro del bloque se anotan en esa corrida y estación."""
    token = _contexto.set((run_id, estacion))
    try:
        yield
    finally:
        _contexto.reset(token)


@contextmanager
def subestacion(estacion: str) -> Iterator[None]:
    """Cambia solo el nombre de la estación (p. ej. el juez del guion); fuera de una corrida, run_id
    queda None."""
    actual = _contexto.get()
    with atribuir(actual[0] if actual else None, estacion):
        yield


class TopeDiarioSuperado(Exception):
    """El perfil ya ha gastado hoy su tope diario en modelos: no se llama al modelo."""

    def __init__(self, perfil: str, gastado: Decimal, tope: Decimal) -> None:
        self.perfil, self.gastado, self.tope = perfil, gastado, tope
        super().__init__(
            f"Se ha alcanzado el tope diario del perfil {perfil}: "
            f"{formatear_usd(gastado)} gastados de {formatear_usd(tope)}"
        )


def no_reintentar_tope(e: BaseException) -> bool:
    """`should_retry` de los pasos de DBOS: repetir un paso no arregla un tope alcanzado."""
    return not isinstance(e, TopeDiarioSuperado)


def comprobar_tope() -> None:
    """Lanza TopeDiarioSuperado si el perfil de la llamada ya ha gastado hoy su tope.

    El perfil es el de la corrida en curso (por su run_id) o, fuera de una corrida, el activo. Sin
    tope en la ficha no consulta la base. Si no se puede medir el gasto se deja pasar y se avisa
    en el log: un fallo de la base no debe parar la producción."""
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from fabrica.orquestacion.eventos import perfil_de_run_id
    from fabrica.perfiles import ficha
    from fabrica.settings import cargar

    actual = _contexto.get()
    perfil = perfil_de_run_id(actual[0]) if actual and actual[0] else ficha.activo()
    if not ficha.fichero("perfil.toml", perfil).is_file():
        return
    tope = ficha.cargar(perfil).tope_diario_usd
    if tope is None:
        return
    try:
        from fabrica.estado import repositorio as repo

        zona = cargar().zona_horaria
        gastado = Decimal(repo.coste_del_dia(datetime.now(ZoneInfo(zona)).date(), zona, perfil))
    except Exception as e:  # noqa: BLE001 - no poder medir el gasto no para la producción
        detalle = "" if _es_de_conexion(e) else f": {e}"
        log.warning("No se pudo comprobar el tope de %s: %s%s", perfil, type(e).__name__, detalle)
        return
    if gastado >= tope:
        raise TopeDiarioSuperado(perfil, gastado, tope)


def registrar_uso(
    modelo: str,
    tokens_entrada: int | None,
    tokens_salida: int | None,
    coste: Decimal | None = None,
) -> None:
    """Anota una llamada, también las de fuera de una corrida (run_id None).

    `coste` fija el importe cuando ya se conoce; si no, se calcula con la tabla de precios.

    Nunca lanza: un fallo al medir no debe tumbar la corrida."""
    actual = _contexto.get() or (None, FUERA_DE_CORRIDA)
    try:
        from fabrica.estado import repositorio as repo

        repo.guardar_consumo(
            actual[0],
            actual[1],
            modelo,
            tokens_entrada,
            tokens_salida,
            coste if coste is not None else calcular_coste(modelo, tokens_entrada, tokens_salida),
        )
    except Exception as e:  # noqa: BLE001 - medir el consumo nunca tumba la corrida
        # El mensaje de un fallo de conexión lleva la ruta de la base: no se escribe.
        detalle = "" if _es_de_conexion(e) else f": {e}"
        log.warning("No se pudo registrar el consumo (%s): %s%s", modelo, type(e).__name__, detalle)


def _es_de_conexion(e: Exception) -> bool:
    """Base no disponible (bloqueada, fichero inaccesible o ruta inválida): el mensaje lleva la ruta."""
    import sqlite3

    return isinstance(e, sqlite3.OperationalError)
