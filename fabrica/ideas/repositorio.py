"""Piezas candidatas e ideas guardadas."""

import json
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from fabrica.estado.repositorio import conexion
from fabrica.estado.valores import AHORA_SQL, a_iso, a_json, de_iso, de_json
from fabrica.orquestacion.eventos import perfil_de_run_id
from fabrica.perfiles.ficha import activo as perfil_activo


class ArticuloYaUsado(ValueError):
    """Otra corrida convirtió ya el mismo artículo en una idea."""


@dataclass(frozen=True)
class PiezaRef:
    id: int
    autor: str
    titulo: str
    url: str
    publicado: datetime | None
    vistas: int | None
    ritmo: float | None  # visitas de la pieza entre la media de visitas de su autor


@dataclass(frozen=True)
class IdeaGuardada:
    id: int
    titulo: str
    gancho: str
    por_que_funciona: str
    encaje: str
    oferta: str
    puntuacion: int
    piezas: list[int]
    estado: str
    consejo: str | None = None  # las ideas anteriores al consejo no lo tienen
    # Artículo del blog del que parte la idea; las ideas anteriores no lo tienen.
    articulo_url: str | None = None
    articulo_titulo: str | None = None
    articulo_texto: str | None = None


COLUMNAS_IDEA = (
    "id, titulo, gancho, por_que_funciona, encaje, oferta, puntuacion, piezas, estado, consejo,"
    " articulo_url, articulo_titulo, articulo_texto"
)


def _idea(fila) -> IdeaGuardada:
    """Una fila con `COLUMNAS_IDEA`; `piezas` viene como JSON."""
    return IdeaGuardada(*fila[:7], de_json(fila[7], []), *fila[8:13])


def _pieza(fila) -> PiezaRef:
    return PiezaRef(*fila[:4], de_iso(fila[4]), *fila[5:7])


def piezas_candidatas(dias: int = 60, limite: int = 40) -> list[PiezaRef]:
    """Piezas recientes de competidores aprobados, las que más superan la media de su autor primero."""
    with conexion() as con:
        filas = con.execute(
            """
            select id, nombre, titulo, url, publicado, vistas, ritmo from (
              select p.id, c.nombre, p.titulo, p.url, p.publicado, p.vistas,
                     p.vistas * 1.0 / nullif(avg(p.vistas) over (partition by p.competidor_id), 0) as ritmo
              from piezas_vigiladas p
              join competidores c on c.id = p.competidor_id
              where c.perfil = ? and c.estado = 'aprobado'
            ) t
            where vistas is not null and publicado >= ?
            order by ritmo desc nulls last, vistas desc nulls last
            limit ?
            """,
            (perfil_activo(), a_iso(datetime.now(UTC) - timedelta(days=dias)), limite),
        ).fetchall()
    return [_pieza(f) for f in filas]


def titulos_recientes(limite: int = 20) -> list[str]:
    with conexion() as con:
        filas = con.execute(
            "select titulo from ideas where perfil = ? order by creada_en desc limit ?",
            (perfil_activo(), limite),
        ).fetchall()
    return [f[0] for f in filas]


def guardar(
    titulo: str,
    gancho: str,
    por_que_funciona: str,
    encaje: str,
    oferta: str,
    puntuacion: int,
    piezas: list[int],
    senales: list[int] | None = None,
    consejo: str | None = None,
    articulo: tuple[str, str, str] | None = None,
    forzado: bool = False,
) -> int:
    """Guarda la idea propuesta. `articulo` es (url, título, texto) del artículo del que parte.

    La idea y la marca de artículo usado van en una sola transacción: o quedan las dos o ninguna.
    Si otro proceso ya usó el artículo y no se forzó, falla con ArticuloYaUsado sin guardar nada."""
    url, titulo_articulo, texto_articulo = articulo or (None, None, None)
    with conexion() as con:
        if url:
            marcado = con.execute(
                "insert into articulos_usados (perfil, url) values (?, ?)"
                " on conflict (perfil, url) do nothing returning url",
                (perfil_activo(), url),
            ).fetchone()
            if marcado is None and not forzado:
                raise ArticuloYaUsado(f"El artículo {url} ya se usó en otra corrida")
        fila = con.execute(
            "insert into ideas"
            " (titulo, gancho, por_que_funciona, encaje, oferta, puntuacion, piezas, senales, consejo, perfil,"
            " articulo_url, articulo_titulo, articulo_texto)"
            " values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) returning id",
            (
                titulo,
                gancho,
                por_que_funciona,
                encaje,
                oferta,
                puntuacion,
                a_json(piezas),
                a_json(senales or []),
                consejo,
                perfil_activo(),
                url,
                titulo_articulo,
                texto_articulo,
            ),
        ).fetchone()
    return int(fila[0])


def articulos_usados() -> set[str]:
    """URLs de los artículos que el perfil activo ya ha convertido en ideas."""
    with conexion() as con:
        filas = con.execute(
            "select url from articulos_usados where perfil = ?", (perfil_activo(),)
        ).fetchall()
    return {f[0] for f in filas}


def es_de_otro_perfil(idea_id: int) -> bool:
    """True si el elemento existe y pertenece a un perfil distinto del activo."""
    with conexion() as con:
        fila = con.execute("select perfil from ideas where id = ?", (idea_id,)).fetchone()
    return fila is not None and fila[0] != perfil_activo()


def _liberar_articulo(con, perfil: str, url: str | None) -> None:
    """El artículo de una idea descartada vuelve a estar disponible para su perfil."""
    if url:
        con.execute("delete from articulos_usados where perfil = ? and url = ?", (perfil, url))


def decidir(idea_id: int, estado: str) -> bool:
    """Guarda o descarta una idea propuesta. False si no existe o ya estaba decidida.

    Al descartar, su artículo se libera en la misma transacción."""
    if estado not in ("guardada", "descartada"):
        raise ValueError(f"estado no válido: {estado}")
    with conexion() as con:
        fila = con.execute(
            f"update ideas set estado = ?, decidida_en = {AHORA_SQL}"
            " where id = ? and estado = 'propuesta' and perfil = ? returning perfil, articulo_url",
            (estado, idea_id, perfil_activo()),
        ).fetchone()
        if fila and estado == "descartada":
            _liberar_articulo(con, fila[0], fila[1])
        return fila is not None


def retirar(idea_id: int) -> bool:
    """Descarta una idea ya guardada (aún sin producir) y libera su artículo.

    False si no existe o no está guardada."""
    with conexion() as con:
        fila = con.execute(
            f"update ideas set estado = 'descartada', decidida_en = {AHORA_SQL}"
            " where id = ? and estado = 'guardada' returning perfil, articulo_url",
            (idea_id,),
        ).fetchone()
        if fila:
            _liberar_articulo(con, fila[0], fila[1])
        return fila is not None


def por_estado(estado: str) -> list[IdeaGuardada]:
    with conexion() as con:
        filas = con.execute(
            f"select {COLUMNAS_IDEA}"
            " from ideas where perfil = ? and estado = ? order by puntuacion desc, id desc",
            (perfil_activo(), estado),
        ).fetchall()
    return [_idea(f) for f in filas]


def tomar_para_produccion(run_id: str) -> IdeaGuardada | None:
    """Reserva la idea guardada mejor puntuada para esta corrida. None si no hay ninguna.

    Las ideas con consejo van antes que las antiguas sin él, aunque puntúen menos."""
    with conexion() as con:
        previa = con.execute(
            f"select {COLUMNAS_IDEA} from ideas where run_id = ? and estado = 'producida'",
            (run_id,),
        ).fetchone()
        if previa:  # un reintento del paso devuelve la misma idea, no reserva otra
            return _idea(previa)
        # `conexion` abre la transacción con `begin immediate`: ninguna otra corrida reserva a la vez.
        fila = con.execute(
            f"""
            update ideas set estado = 'producida', run_id = ?, producida_en = {AHORA_SQL}
            where id = (
              select id from ideas where perfil = ? and estado = 'guardada'
              order by (consejo is null), puntuacion desc, id limit 1
            )
            returning {COLUMNAS_IDEA}
            """,
            (run_id, perfil_de_run_id(run_id)),
        ).fetchone()
        if fila and fila[10]:
            con.execute(
                "update articulos_usados set run_id = ? where perfil = ? and url = ?",
                (run_id, perfil_de_run_id(run_id), fila[10]),
            )
    return _idea(fila) if fila else None


def devolver(run_id: str) -> int:
    """Su idea vuelve a estar guardada para la siguiente, salvo que la corrida ya haya publicado."""
    with conexion() as con:
        cur = con.execute(
            "update ideas set estado = 'guardada', run_id = null, producida_en = null"
            " where run_id = ? and estado = 'producida'"
            " and exists (select 1 from runs where run_id = ?"
            " and estado in ('programada', 'investigando', 'produciendo', 'esperando_aprobacion'))",
            (run_id, run_id),
        )
        return cur.rowcount


def piezas_de(ids: list[int]) -> list[PiezaRef]:
    with conexion() as con:
        filas = con.execute(
            "select p.id, c.nombre, p.titulo, p.url, p.publicado, p.vistas, null"
            " from piezas_vigiladas p join competidores c on c.id = p.competidor_id"
            " where p.id in (select value from json_each(?)) order by p.id",
            (json.dumps(ids),),
        ).fetchall()
    return [_pieza(f) for f in filas]
