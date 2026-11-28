"""Tablas de competidores y piezas vigiladas. Mismo patrón que el resto: una conexión corta por operación."""

from datetime import datetime

from fabrica.estado.repositorio import conexion
from fabrica.perfiles.ficha import activo as perfil_activo
from fabrica.vigilancia.modelos import Candidato, Competidor, Pieza

ESTADOS = ("propuesto", "aprobado", "descartado")


def proponer(candidato: Candidato, motivo: str, aprobado: bool = False) -> int | None:
    """Guarda el candidato como propuesto (o ya aprobado, en una sola sentencia). Devuelve su id, o None
    si ya existía en cualquier estado (un descartado no vuelve a proponerse)."""
    with conexion() as con:
        fila = con.execute(
            "insert into fabrica.competidores (plataforma, identificador, nombre, url, descripcion,"
            " seguidores, motivo, estado, decidido_en, perfil)"
            " values (%s, %s, %s, %s, %s, %s, %s, %s, case when %s then now() end, %s)"
            " on conflict (perfil, plataforma, identificador) do nothing returning id",
            (
                candidato.plataforma,
                candidato.identificador,
                candidato.nombre,
                candidato.url,
                candidato.descripcion,
                candidato.seguidores,
                motivo,
                "aprobado" if aprobado else "propuesto",
                aprobado,
                perfil_activo(),
            ),
        ).fetchone()
    return int(fila[0]) if fila else None


def conocidos(plataforma: str) -> set[str]:
    """Identificadores ya vistos (en cualquier estado) de una plataforma."""
    with conexion() as con:
        filas = con.execute(
            "select identificador from fabrica.competidores where perfil = %s and plataforma = %s",
            (perfil_activo(), plataforma),
        ).fetchall()
    return {f[0] for f in filas}


def es_de_otro_perfil(competidor_id: int) -> bool:
    """True si el elemento existe y pertenece a un perfil distinto del activo."""
    with conexion() as con:
        fila = con.execute(
            "select perfil from fabrica.competidores where id = %s", (competidor_id,)
        ).fetchone()
    return fila is not None and fila[0] != perfil_activo()


def decidir(competidor_id: int, estado: str) -> bool:
    """Aprueba o descarta un competidor propuesto. False si no existe o ya estaba decidido."""
    if estado not in ("aprobado", "descartado"):
        raise ValueError(f"estado no válido: {estado}")
    with conexion() as con:
        cur = con.execute(
            "update fabrica.competidores set estado = %s, decidido_en = now()"
            " where id = %s and estado = 'propuesto' and perfil = %s",
            (estado, competidor_id, perfil_activo()),
        )
        return cur.rowcount == 1


def dejar(competidor_id: int) -> bool:
    """Deja de vigilar a un competidor aprobado (pasa a descartado). False si no estaba aprobado."""
    with conexion() as con:
        cur = con.execute(
            "update fabrica.competidores set estado = 'descartado', decidido_en = now()"
            " where id = %s and estado = 'aprobado'",
            (competidor_id,),
        )
        return cur.rowcount == 1


def por_estado(estado: str) -> list[Competidor]:
    with conexion() as con:
        filas = con.execute(
            "select id, plataforma, identificador, nombre, url from fabrica.competidores"
            " where perfil = %s and estado = %s order by id",
            (perfil_activo(), estado),
        ).fetchall()
    return [Competidor(*f) for f in filas]


def guardar_piezas(competidor_id: int, piezas: list[Pieza]) -> int:
    """Inserta o actualiza las métricas de cada pieza. Devuelve cuántas se guardaron."""
    perfil = perfil_activo()
    with conexion() as con:
        for p in piezas:
            con.execute(
                "insert into fabrica.piezas_vigiladas (competidor_id, plataforma, id_externo, url,"
                " titulo, publicado, vistas, likes, comentarios, perfil, descripcion)"
                " values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)"
                " on conflict (perfil, plataforma, id_externo) do update set vistas = excluded.vistas,"
                " likes = excluded.likes, comentarios = excluded.comentarios, titulo = excluded.titulo,"
                " descripcion = coalesce(nullif(excluded.descripcion, ''), fabrica.piezas_vigiladas.descripcion),"
                " capturado_en = now()",
                (
                    competidor_id,
                    p.plataforma,
                    p.id_externo,
                    p.url,
                    p.titulo,
                    p.publicado,
                    p.vistas,
                    p.likes,
                    p.comentarios,
                    perfil,
                    p.descripcion or None,
                ),
            )
    return len(piezas)


def resumen() -> dict[str, int]:
    """Recuentos para `fabrica estado`."""
    with conexion() as con:
        por = dict(
            con.execute(
                "select estado, count(*) from fabrica.competidores where perfil = %s group by estado",
                (perfil_activo(),),
            ).fetchall()
        )
        piezas = con.execute(
            "select count(*) from fabrica.piezas_vigiladas where perfil = %s", (perfil_activo(),)
        ).fetchone()
    return {**{e: int(por.get(e, 0)) for e in ESTADOS}, "piezas": int(piezas[0])}


def rendimiento() -> list[tuple[int, str, str, int, float | None, datetime | None]]:
    """Por cada competidor aprobado: (id, plataforma, nombre, piezas, media de vistas, última publicación)."""
    with conexion() as con:
        filas = con.execute(
            "select c.id, c.plataforma, c.nombre, count(p.id), avg(p.vistas)::float8, max(p.publicado)"
            " from fabrica.competidores c left join fabrica.piezas_vigiladas p on p.competidor_id = c.id"
            " where c.perfil = %s and c.estado = 'aprobado' group by c.id order by c.id",
            (perfil_activo(),),
        ).fetchall()
    return [tuple(f) for f in filas]  # type: ignore[misc]


def detalle() -> list[dict]:
    """Todos los competidores con su motivo y, si hay piezas, cuántas y su media de vistas (para el panel)."""
    with conexion() as con:
        filas = con.execute(
            "select c.id, c.plataforma, c.nombre, c.url, c.estado, coalesce(c.motivo, ''),"
            " count(p.id), avg(p.vistas)::float8, max(p.publicado)"
            " from fabrica.competidores c left join fabrica.piezas_vigiladas p on p.competidor_id = c.id"
            " group by c.id order by c.plataforma, c.id"
        ).fetchall()
    claves = ("id", "plataforma", "nombre", "url", "estado", "motivo", "piezas", "media", "ultima")
    return [dict(zip(claves, f, strict=True)) for f in filas]
