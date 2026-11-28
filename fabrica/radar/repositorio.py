"""Tabla `fabrica.radar_juicios` y las lecturas de piezas que necesita el radar.

Todas las consultas llevan el perfil por parámetro: un perfil nunca ve juicios ni piezas de otro."""

from datetime import date, datetime
from decimal import Decimal

from fabrica.estado.repositorio import conexion
from fabrica.radar.modelos import Juicio, JuicioGuardado, PiezaPendiente

PLATAFORMA = "youtube"


def pendientes(perfil: str, semana: date, desde: datetime) -> list[PiezaPendiente]:
    """Piezas de competidores aprobados publicadas desde `desde` que no tienen juicio esa semana."""
    with conexion() as con:
        filas = con.execute(
            "select p.id, c.nombre, p.titulo, p.url, p.publicado, p.vistas, p.likes, p.comentarios,"
            " coalesce(p.descripcion, '')"
            " from fabrica.piezas_vigiladas p join fabrica.competidores c on c.id = p.competidor_id"
            " where p.perfil = %s and c.perfil = %s and c.estado = 'aprobado' and p.plataforma = %s"
            " and p.publicado >= %s"
            " and not exists (select 1 from fabrica.radar_juicios j"
            "   where j.perfil = %s and j.pieza_id = p.id and j.semana = %s)"
            " order by p.publicado desc, p.id",
            (perfil, perfil, PLATAFORMA, desde, perfil, semana),
        ).fetchall()
    return [PiezaPendiente(*f) for f in filas]


def guardar(
    perfil: str, pieza_id: int, semana: date, juicio: Juicio, coste_usd: Decimal | None
) -> bool:
    """Guarda el juicio. False si la pieza ya estaba juzgada esa semana (no se duplica)."""
    with conexion() as con:
        cur = con.execute(
            "insert into fabrica.radar_juicios"
            " (perfil, pieza_id, semana, puntuacion, categoria, motivo, coste_usd)"
            " select %s, p.id, %s, %s, %s, %s, %s from fabrica.piezas_vigiladas p"
            " where p.id = %s and p.perfil = %s"
            " on conflict (perfil, pieza_id, semana) do nothing",
            (
                perfil,
                semana,
                juicio.puntuacion,
                juicio.categoria,
                juicio.motivo,
                coste_usd,
                pieza_id,
                perfil,
            ),
        )
        return cur.rowcount == 1


def listar(perfil: str, semana: date, maximo: int | None = None) -> list[JuicioGuardado]:
    """Juicios de la semana, de mayor a menor nota."""
    consulta = (
        "select p.id, c.nombre, p.titulo, p.url, j.puntuacion, j.categoria, j.motivo, j.coste_usd"
        " from fabrica.radar_juicios j"
        " join fabrica.piezas_vigiladas p on p.id = j.pieza_id"
        " join fabrica.competidores c on c.id = p.competidor_id"
        " where j.perfil = %s and p.perfil = %s and c.perfil = %s and j.semana = %s"
        " order by j.puntuacion desc, p.publicado desc nulls last, p.id"
    )
    parametros: tuple = (perfil, perfil, perfil, semana)
    if maximo is not None:
        consulta += " limit %s"
        parametros += (maximo,)
    with conexion() as con:
        filas = con.execute(consulta, parametros).fetchall()
    return [JuicioGuardado(*f) for f in filas]


def contar(perfil: str, semana: date) -> int:
    with conexion() as con:
        fila = con.execute(
            "select count(*) from fabrica.radar_juicios where perfil = %s and semana = %s",
            (perfil, semana),
        ).fetchone()
    return int(fila[0])


def ahora_bd() -> datetime:
    """Hora de la base: con ella se mide el gasto de una corrida sin depender del reloj local."""
    with conexion() as con:
        return con.execute("select now()").fetchone()[0]


def gasto_desde(perfil: str, inicio: datetime) -> Decimal:
    """Coste anotado por el radar de ese perfil desde `inicio` (estación `radar` de consumo_llm)."""
    with conexion() as con:
        fila = con.execute(
            "select coalesce(sum(coste_usd), 0) from fabrica.consumo_llm"
            " where perfil = %s and estacion = 'radar' and creado >= %s",
            (perfil, inicio),
        ).fetchone()
    return Decimal(fila[0])
