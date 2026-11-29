"""Datos que enseña la página de estado. Cada bloque falla por separado: sin una tabla, el resto se ve."""

import json
import logging
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

from fabrica.settings import Settings
from fabrica.settings import base_viva as _base_viva

log = logging.getLogger("fabrica.panel")
# Segundos sin sondeo de Telegram a partir de los cuales se considera que el bot no escucha.
LATIDO_MAXIMO = 150


def _bloque(nombre: str, calcular) -> Any:
    try:
        return calcular()
    except Exception as e:  # noqa: BLE001 - un bloque roto no debe dejar la página en blanco
        log.warning("El panel no pudo leer %s: %s", nombre, e)
        return None


def bot_de_perfil(perfil: str) -> dict[str, Any]:
    """Estado del bot de Telegram del perfil: escuchando, sin latido, sin configurar o claves inválidas.

    El panel corre en el mismo proceso que `servir`, así que el latido en memoria es el del bot real."""
    from fabrica.canales.bots import bot_de
    from fabrica.perfiles.claves import ClavesInvalidas

    try:
        bot = bot_de(perfil, exigir_chat=False)
    except ClavesInvalidas as e:
        log.warning("Claves inválidas en %s: %s", perfil, e)
        return {"estado": "claves_invalidas", "texto": "Claves inválidas", "segundos": None}
    if bot is None:
        return {"estado": "sin_configurar", "texto": "Sin configurar", "segundos": None}
    segundos = bot.segundos_desde_latido()
    if segundos is not None and segundos <= LATIDO_MAXIMO:
        return {"estado": "escuchando", "texto": "Escuchando", "segundos": int(segundos)}
    return {"estado": "sin_latido", "texto": "Sin latido", "segundos": None}


def configuracion(a: Settings, perfil: str | None = None) -> list[tuple[str, bool]]:
    """Qué está definido, nunca su valor."""
    from fabrica.settings import proveedor_listo

    return [
        ("Base de datos", _base_viva(a)),
        (
            f"Clave del proveedor activo ({a.llm_proveedor or 'sin elegir'})",
            proveedor_listo(a),
        ),
        ("Clave de YouTube", bool(a.youtube_api_key)),
    ]


def corridas(a: Settings, perfil: str) -> list[dict]:
    from fabrica.estado.repositorio import conexion, ultimos_runs
    from fabrica.estado.valores import a_decimal
    from fabrica.perfiles.ficha import en_perfil

    zona = ZoneInfo(a.zona_horaria)
    with en_perfil(perfil):
        runs = ultimos_runs(8)
    costes: dict[str, Decimal] = {}
    if runs:
        # Una sola consulta para todas las corridas, no una por fila.
        with conexion() as con:
            filas = con.execute(
                "select run_id, coalesce(sum(coste_usd), 0) from consumo_llm"
                " where run_id in (select value from json_each(?)) group by run_id",
                (json.dumps([r[0] for r in runs]),),
            ).fetchall()
        costes = {run_id: a_decimal(coste) for run_id, coste in filas}
    return [
        {
            "id": run_id,
            "estado": estado,
            "inicio": inicio.astimezone(zona),
            "coste": costes.get(run_id, Decimal(0)),
        }
        for run_id, estado, inicio in runs
    ]


def competencia(perfil: str) -> dict[str, int]:
    from fabrica.perfiles.ficha import en_perfil
    from fabrica.vigilancia import repositorio

    with en_perfil(perfil):
        return repositorio.resumen()


def senales(perfil: str) -> dict[str, int]:
    from fabrica.perfiles.ficha import en_perfil
    from fabrica.senales import repositorio

    with en_perfil(perfil):
        return repositorio.resumen()


def resumen_estado(a: Settings, perfil: str) -> dict[str, Any]:
    """Todo lo de la página de inicio. Un bloque que no se pudo leer vale `None`.

    Si la base de datos falla en el primer bloque, los demás no la vuelven a intentar: cada intento
    puede tardar un minuto y la página no debe colgarse.
    """
    from importlib.metadata import PackageNotFoundError, version

    try:
        v = version("mi-fabrica")
    except PackageNotFoundError:
        v = "desconocida"
    base_viva = _base_viva(a)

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
        "configuracion": _bloque("la configuración", lambda: configuracion(a, perfil)),
        "corridas": de_la_base("las corridas", lambda: corridas(a, perfil)),
        "competencia": de_la_base("la competencia", lambda: competencia(perfil)),
        "senales": de_la_base("las señales", lambda: senales(perfil)),
        "nocturna_activa": a.corrida_nocturna_activa,
        "modo_publicacion": a.publicacion_modo,
    }
