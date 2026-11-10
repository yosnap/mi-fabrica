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
    from fabrica.estado.repositorio import conexion, ultimos_runs
    from fabrica.llm.consumo import formatear_usd

    zona = ZoneInfo(a.zona_horaria)
    runs = ultimos_runs(8)
    costes: dict[str, Decimal] = {}
    if runs:
        # Una sola consulta para todas las corridas, no una por fila.
        with conexion() as con:
            costes = dict(
                con.execute(
                    "select run_id, coalesce(sum(coste_usd), 0) from fabrica.consumo_llm"
                    " where run_id = any(%s) group by run_id",
                    ([r[0] for r in runs],),
                ).fetchall()
            )
    return [
        {
            "id": run_id,
            "estado": estado,
            "etiqueta": estado.replace("_", " "),
            "inicio": f"{inicio.astimezone(zona):%Y-%m-%d %H:%M}",
            "coste": formatear_usd(costes.get(run_id, Decimal(0))),
        }
        for run_id, estado, inicio in runs
    ]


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
    """Todo lo de la página de inicio. Un bloque que no se pudo leer vale `None`.

    Si la base de datos falla en el primer bloque, los demás no la vuelven a intentar: cada intento
    puede tardar un minuto y la página no debe colgarse.
    """
    from importlib.metadata import PackageNotFoundError, version

    try:
        v = version("mi-fabrica")
    except PackageNotFoundError:
        v = "desconocida"
    base_viva = bool(a.database_url)

    def de_la_base(nombre: str, calcular):
        nonlocal base_viva
        if not base_viva:
            return None
        valor = _bloque(nombre, calcular)
        if valor is None:
            base_viva = False
        return valor

    return {
        "version": v,
        "configuracion": _bloque("la configuración", lambda: configuracion(a)),
        "corridas": de_la_base("las corridas", lambda: corridas(a)),
        "coste_hoy": de_la_base("el coste de hoy", lambda: coste_de_hoy(a)),
        "competencia": de_la_base("la competencia", competencia),
        "senales": de_la_base("las señales", senales),
        "nocturna_activa": a.corrida_nocturna_activa,
        "modo_publicacion": a.publicacion_modo,
    }
