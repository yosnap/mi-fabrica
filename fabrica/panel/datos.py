"""Datos que enseña la página de estado. Cada bloque falla por separado: sin una tabla, el resto se ve."""

import logging
from datetime import datetime
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

from fabrica.settings import Settings

log = logging.getLogger("fabrica.panel")


def _bloque(nombre: str, calcular) -> Any:
    try:
        return calcular()
    except Exception as e:  # noqa: BLE001 - un bloque roto no debe dejar la página en blanco
        log.warning("El panel no pudo leer %s: %s", nombre, e)
        return None


def configuracion(a: Settings) -> list[tuple[str, bool]]:
    """Qué está definido, nunca su valor."""
    from fabrica.settings import proveedor_activo

    return [
        ("Base de datos", bool(a.database_url)),
        (
            f"Clave del proveedor activo ({a.llm_proveedor or 'sin elegir'})",
            bool(proveedor_activo(a)[1]),
        ),
        ("Bot de Telegram", bool(a.telegram_bot_token and a.telegram_chat_id is not None)),
        ("Clave de YouTube", bool(a.youtube_api_key)),
    ]


def corridas(a: Settings) -> list[dict]:
    from fabrica.estado.repositorio import coste_por_estacion, ultimos_runs
    from fabrica.llm.consumo import formatear_usd

    zona = ZoneInfo(a.zona_horaria)
    filas = []
    for run_id, estado, inicio in ultimos_runs(8):
        coste = sum(coste_por_estacion(run_id).values(), Decimal(0))
        filas.append(
            {
                "id": run_id,
                "estado": estado,
                "inicio": f"{inicio.astimezone(zona):%Y-%m-%d %H:%M}",
                "coste": formatear_usd(coste),
            }
        )
    return filas


def coste_de_hoy(a: Settings) -> str:
    from fabrica.estado.repositorio import coste_del_dia
    from fabrica.llm.consumo import formatear_usd

    return formatear_usd(
        coste_del_dia(datetime.now(ZoneInfo(a.zona_horaria)).date(), a.zona_horaria)
    )


def competencia() -> dict[str, int]:
    from fabrica.vigilancia import repositorio

    return repositorio.resumen()


def senales() -> dict[str, int]:
    from fabrica.senales import repositorio

    return repositorio.resumen()


def resumen_estado(a: Settings) -> dict[str, Any]:
    """Todo lo de la página de inicio. Un bloque que no se pudo leer vale `None`."""
    from importlib.metadata import version

    hay_base = bool(a.database_url)
    return {
        "version": version("mi-fabrica"),
        "configuracion": _bloque("la configuración", lambda: configuracion(a)),
        "corridas": _bloque("las corridas", lambda: corridas(a)) if hay_base else None,
        "coste_hoy": _bloque("el coste de hoy", lambda: coste_de_hoy(a)) if hay_base else None,
        "competencia": _bloque("la competencia", competencia) if hay_base else None,
        "senales": _bloque("las señales", senales) if hay_base else None,
        "nocturna_activa": a.corrida_nocturna_activa,
        "modo_publicacion": a.publicacion_modo,
    }
