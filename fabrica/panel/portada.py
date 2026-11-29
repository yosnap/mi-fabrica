"""Datos de la portada de un perfil: qué hay pendiente, cómo está la fábrica, cuánto se gasta y qué dice el radar.

`Portada.resumen(perfil, a)` devuelve un diccionario con cuatro claves, cada una `None` si no se pudo leer
(un bloque roto no deja la página en blanco):

- `pendiente`: `{"corridas": [{"id", "estado", "inicio", "reel", "activo"}], "ideas": [{"id", "titulo",
  "puntuacion"}], "total_ideas"}`. `activo` es `None` si no se pudo comprobar el flujo.
- `salud`: `{"servicio", "bot": {"estado", "texto", "segundos"}, "ultima": {"id", "estado", "inicio"} | None,
  "proximas": [{"nombre", "cuando"}]}`.
- `gasto`: `{"hoy": {estacion: USD}, "semana": {estacion: USD}, "total_hoy", "total_semana", "tope_hoy",
  "tope_semana", "pct_hoy", "pct_semana", "dias"}`; los topes y porcentajes son `None` sin tope en la ficha.
- `radar`: `{"semana", "piezas": [{"id", "competidor", "titulo", "url", "puntuacion", "categoria",
  "motivo"}], "coste", "vacio"}`.

Solo lee: nada se escribe en la base ni fuera del repositorio.
"""

import logging
from collections.abc import Callable
from contextvars import ContextVar
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

from fabrica.panel.lectura import Lecturas
from fabrica.settings import Settings

log = logging.getLogger("fabrica.panel")
BLOQUES = ("pendiente", "salud", "gasto", "radar")
MAX_PENDIENTES = 5
MAX_PIEZAS_PORTADA = 3
ESTADO_ESPERA = "esperando_aprobacion"
Fuente = Callable[[str, Settings, datetime], Any]
# Mientras una portada se lee con la base caída, `_salud` no la consulta (solo `ultima` depende de ella).
_base_caida: ContextVar[bool] = ContextVar("base_caida", default=False)


def inicio_de_hoy(ahora: datetime) -> datetime:
    return ahora.replace(hour=0, minute=0, second=0, microsecond=0)


def inicio_de_semana(ahora: datetime) -> datetime:
    """Lunes a las 00:00 en la zona de `ahora`."""
    return inicio_de_hoy(ahora) - timedelta(days=ahora.weekday())


def porcentaje(gastado: Decimal, tope: Decimal | None) -> int | None:
    if tope is None or tope <= 0:
        return None
    return int(min(gastado / tope * 100, Decimal(999)))


def _pendiente(perfil: str, a: Settings, ahora: datetime, maximo: int = MAX_PENDIENTES) -> dict:
    from fabrica.estado.repositorio import lectura
    from fabrica.estado.valores import de_iso
    from fabrica.panel import consultas
    from fabrica.panel.corridas import _flujo_activo

    with lectura() as con:
        filas = con.execute(
            "select r.run_id, r.estado, r.iniciado, exists("
            " select 1 from artefactos x where x.run_id = r.run_id and x.tipo = 'reel')"
            " from runs r where r.perfil = ? and r.estado = ?"
            " order by r.iniciado desc limit ?",
            (perfil, ESTADO_ESPERA, maximo),
        ).fetchall()
    corridas = []
    for run_id, estado, inicio, reel in filas:
        try:
            activo: bool | None = _flujo_activo(run_id)
        except Exception as e:  # noqa: BLE001 - no poder comprobar el flujo no quita la corrida de la lista
            log.warning("El panel no pudo comprobar el flujo de %s: %s", run_id, e)
            activo = None
        corridas.append(
            {
                "id": run_id,
                "estado": estado,
                "inicio": de_iso(inicio),
                "reel": bool(reel),
                "activo": activo,
            }
        )
    ideas, total, _ = consultas.ideas(perfil, "propuesta", 1)
    return {
        "corridas": corridas,
        "ideas": [
            {"id": i["id"], "titulo": i["titulo"], "puntuacion": i["puntuacion"]}
            for i in ideas[:maximo]
        ],
        "total_ideas": total,
    }


def proxima_ejecucion(cron: str, zona: str, ahora: datetime) -> datetime | None:
    """Próxima vez que salta un cron en esa zona; `None` si no se puede calcular."""
    from croniter import croniter  # un fallo de importación debe verse, no degradar en silencio

    try:
        return croniter(cron, ahora.astimezone(ZoneInfo(zona))).get_next(datetime)
    except Exception as e:  # noqa: BLE001
        log.warning("El panel no pudo calcular la próxima ejecución de %r: %s", cron, e)
        return None


def _proximas(perfil: str, ahora: datetime) -> list[dict]:
    from dbos import DBOS

    from fabrica.orquestacion import programacion

    etiquetas = {
        programacion.nombre_nocturna(perfil): ("Corrida nocturna", programacion.PREFIJO_NOCTURNA),
        programacion.nombre_radar(perfil): ("Radar semanal", programacion.PREFIJO_RADAR),
    }
    resultado = []
    for nombre, (etiqueta, prefijo) in etiquetas.items():
        for s in DBOS.list_schedules(schedule_name_prefix=prefijo):
            if s["schedule_name"] != nombre:
                continue
            cuando = proxima_ejecucion(
                s["schedule"], s.get("cron_timezone") or str(ahora.tzinfo), ahora
            )
            if cuando is not None:
                resultado.append({"nombre": etiqueta, "cuando": cuando})
    return sorted(resultado, key=lambda p: p["cuando"])


def _salud(perfil: str, a: Settings, ahora: datetime) -> dict:
    from fabrica.estado.repositorio import lectura
    from fabrica.estado.valores import de_iso
    from fabrica.panel.datos import bot_de_perfil

    fila = None
    if not _base_caida.get():
        try:
            with lectura() as con:
                fila = con.execute(
                    "select run_id, estado, iniciado from runs where perfil = ?"
                    " order by iniciado desc limit 1",
                    (perfil,),
                ).fetchone()
        except Exception as e:  # noqa: BLE001 - sin base el bot y las programaciones se siguen viendo
            log.warning("El panel no pudo leer la última corrida de %s: %s", perfil, e)
    try:
        proximas = _proximas(perfil, ahora)
    except Exception as e:  # noqa: BLE001 - sin programaciones el resto de la salud se sigue viendo
        log.warning("El panel no pudo leer las programaciones: %s", e)
        proximas = []
    return {
        "servicio": True,  # esta misma respuesta sale del proceso del servicio
        "bot": bot_de_perfil(perfil),
        "ultima": {"id": fila[0], "estado": fila[1], "inicio": de_iso(fila[2])} if fila else None,
        "proximas": proximas,
    }


def _gasto(perfil: str, a: Settings, ahora: datetime) -> dict:
    from fabrica.estado.repositorio import lectura
    from fabrica.estado.valores import a_decimal, a_iso
    from fabrica.perfiles import ficha

    hoy, lunes = inicio_de_hoy(ahora), inicio_de_semana(ahora)
    with lectura() as con:
        filas = con.execute(
            "select estacion,"
            " coalesce(sum(coste_usd) filter (where creado >= ?), 0),"
            " coalesce(sum(coste_usd), 0)"
            " from consumo_llm where perfil = ? and creado >= ?"
            " group by estacion order by 3 desc",
            (a_iso(hoy), perfil, a_iso(lunes)),
        ).fetchall()
    por_hoy = {e: a_decimal(h) for e, h, _ in filas if h}
    por_semana = {e: a_decimal(s) for e, _, s in filas if s}
    total_hoy, total_semana = (
        sum(por_hoy.values(), Decimal(0)),
        sum(por_semana.values(), Decimal(0)),
    )
    try:
        tope = ficha.cargar(perfil).tope_diario_usd
    except (ficha.FichaInvalida, OSError, ValueError):
        tope = None
    dias = ahora.weekday() + 1
    tope_semana = tope * dias if tope is not None else None
    return {
        "hoy": por_hoy,
        "semana": por_semana,
        "total_hoy": total_hoy,
        "total_semana": total_semana,
        "tope_hoy": tope,
        "tope_semana": tope_semana,
        "pct_hoy": porcentaje(total_hoy, tope),
        "pct_semana": porcentaje(total_semana, tope_semana),
        "dias": dias,
    }


def _radar(perfil: str, a: Settings, ahora: datetime, maximo: int = MAX_PIEZAS_PORTADA) -> dict:
    from fabrica.radar import repositorio
    from fabrica.radar.servicio import lunes_de

    semana: date = lunes_de(ahora)
    juicios = repositorio.listar(perfil, semana, maximo=maximo)
    return {
        "semana": semana,
        "piezas": [
            {
                "id": j.pieza_id,
                "competidor": j.competidor,
                "titulo": j.titulo,
                "url": j.url,
                "puntuacion": j.puntuacion,
                "categoria": j.categoria,
                "motivo": j.motivo,
            }
            for j in juicios
        ],
        "coste": repositorio.gasto_desde(perfil, inicio_de_semana(ahora)),
        "vacio": not juicios,
    }


FUENTES: dict[str, Fuente] = {
    "pendiente": _pendiente,
    "salud": _salud,
    "gasto": _gasto,
    "radar": _radar,
}


def probar_base() -> None:
    """Una conexión mínima: falla (tras los reintentos de `lectura`) si la base no responde."""
    from fabrica.estado.repositorio import lectura

    with lectura() as con:
        con.execute("select 1")


class Portada:
    """Lee los cuatro bloques con caché corta por bloque: uno lento o caído no frena a los otros.

    Antes de leer los bloques que usan la base se comprueba una sola vez que está viva; si no lo está,
    esos bloques degradan al instante en vez de reintentar la conexión cada uno.
    """

    def __init__(
        self,
        fuentes: dict[str, Fuente] | None = None,
        reloj: Callable[[], datetime] | None = None,
        base: Callable[[], None] = probar_base,
    ) -> None:
        self.fuentes = {**FUENTES, **(fuentes or {})}
        self._reloj = reloj
        self._base = base
        self._lecturas = {b: Lecturas() for b in BLOQUES}
        self._estado_base = Lecturas()

    def invalidar(self) -> None:
        for lectura in self._lecturas.values():
            lectura.invalidar()
        self._estado_base.invalidar()

    def _base_viva(self, perfil: str) -> bool:
        try:
            self._estado_base.obtener((perfil, "base"), self._base)
        except Exception as e:  # noqa: BLE001
            log.warning("El panel no pudo conectar con la base: %s", e)
            return False
        return True

    def resumen(self, perfil: str, a: Settings) -> dict[str, Any]:
        ahora = self._reloj() if self._reloj else datetime.now(UTC)
        ahora = ahora.astimezone(ZoneInfo(a.zona_horaria))
        salida: dict[str, Any] = {}
        base_viva: bool | None = None  # se comprueba la primera vez que un bloque la necesita
        for bloque in BLOQUES:
            fuente = self.fuentes[bloque]
            usa_base = (
                fuente is FUENTES[bloque]
            )  # una fuente sustituida no pasa por la base del panel
            if usa_base and base_viva is None:
                base_viva = self._base_viva(perfil)
            caida = usa_base and base_viva is False
            if caida and bloque != "salud":
                salida[bloque] = None
                continue
            token = _base_caida.set(caida)
            try:
                salida[bloque] = self._lecturas[bloque].obtener(
                    (perfil, bloque), lambda f=fuente: f(perfil, a, ahora)
                )
            except Exception as e:  # noqa: BLE001 - un bloque roto no debe dejar la portada en blanco
                log.warning("El panel no pudo leer el bloque %s de %s: %s", bloque, perfil, e)
                salida[bloque] = None
            finally:
                _base_caida.reset(token)
        return salida
