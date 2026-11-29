"""Tabla `radar_juicios` y las lecturas de piezas que necesita el radar.

Todas las consultas llevan el perfil por parámetro: un perfil nunca ve juicios ni piezas de otro."""

from datetime import date, datetime
from decimal import Decimal

from fabrica.estado.repositorio import conexion, lectura
from fabrica.estado.valores import AHORA_SQL, a_decimal, a_iso, a_real, de_iso
from fabrica.radar.modelos import Juicio, JuicioGuardado, PiezaPendiente

PLATAFORMA = "youtube"


def pendientes(perfil: str, semana: date, desde: datetime) -> list[PiezaPendiente]:
    """Piezas de competidores aprobados publicadas desde `desde` que no tienen juicio esa semana."""
    with lectura() as con:
        filas = con.execute(
            "select p.id, c.nombre, p.titulo, p.url, p.publicado, p.vistas, p.likes, p.comentarios,"
            " coalesce(p.descripcion, '')"
            " from piezas_vigiladas p join competidores c on c.id = p.competidor_id"
            " where p.perfil = ? and c.perfil = ? and c.estado = 'aprobado' and p.plataforma = ?"
            " and p.publicado >= ?"
            " and not exists (select 1 from radar_juicios j"
            "   where j.perfil = ? and j.pieza_id = p.id and j.semana = ?)"
            " order by p.publicado desc, p.id",
            (perfil, perfil, PLATAFORMA, a_iso(desde), perfil, a_iso(semana)),
        ).fetchall()
    return [PiezaPendiente(*f[:4], de_iso(f[4]), *f[5:]) for f in filas]


def guardar(
    perfil: str, pieza_id: int, semana: date, juicio: Juicio, coste_usd: Decimal | None
) -> bool:
    """Guarda el juicio. False si la pieza ya estaba juzgada esa semana (no se duplica)."""
    with conexion() as con:
        cur = con.execute(
            "insert into radar_juicios"
            " (perfil, pieza_id, semana, puntuacion, categoria, motivo, coste_usd)"
            " select ?, p.id, ?, ?, ?, ?, ? from piezas_vigiladas p"
            " where p.id = ? and p.perfil = ?"
            " on conflict (perfil, pieza_id, semana) do nothing",
            (
                perfil,
                a_iso(semana),
                juicio.puntuacion,
                juicio.categoria,
                juicio.motivo,
                a_real(coste_usd),
                pieza_id,
                perfil,
            ),
        )
        return cur.rowcount == 1


def listar(perfil: str, semana: date, maximo: int | None = None) -> list[JuicioGuardado]:
    """Juicios de la semana, de mayor a menor nota."""
    consulta = (
        "select p.id, c.nombre, p.titulo, p.url, j.puntuacion, j.categoria, j.motivo, j.coste_usd"
        " from radar_juicios j"
        " join piezas_vigiladas p on p.id = j.pieza_id"
        " join competidores c on c.id = p.competidor_id"
        " where j.perfil = ? and p.perfil = ? and c.perfil = ? and j.semana = ?"
        " order by j.puntuacion desc, p.publicado desc nulls last, p.id"
    )
    parametros: tuple = (perfil, perfil, perfil, a_iso(semana))
    if maximo is not None:
        consulta += " limit ?"
        parametros += (maximo,)
    with lectura() as con:
        filas = con.execute(consulta, parametros).fetchall()
    return [JuicioGuardado(*f[:7], None if f[7] is None else a_decimal(f[7])) for f in filas]


def contar(perfil: str, semana: date) -> int:
    with lectura() as con:
        fila = con.execute(
            "select count(*) from radar_juicios where perfil = ? and semana = ?",
            (perfil, a_iso(semana)),
        ).fetchone()
    return int(fila[0])


def ahora_bd() -> datetime:
    """Hora de la base: con ella se mide el gasto de una corrida sin depender del reloj local."""
    with lectura() as con:
        return datetime.fromisoformat(con.execute(f"select {AHORA_SQL}").fetchone()[0])


def gasto_desde(perfil: str, inicio: datetime) -> Decimal:
    """Coste anotado por el radar de ese perfil desde `inicio` (estación `radar` de consumo_llm)."""
    with lectura() as con:
        fila = con.execute(
            "select coalesce(sum(coste_usd), 0) from consumo_llm"
            " where perfil = ? and estacion = 'radar' and creado >= ?",
            (perfil, a_iso(inicio)),
        ).fetchone()
    return a_decimal(fila[0])
