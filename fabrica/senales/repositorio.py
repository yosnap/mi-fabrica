"""Señales del mercado guardadas en la base."""

import json
from datetime import UTC, datetime, timedelta

from fabrica.estado.repositorio import conexion, lectura
from fabrica.estado.valores import a_iso
from fabrica.perfiles.ficha import activo as perfil_activo
from fabrica.senales.modelos import TIPOS, Senal, SenalRef


def _desde(dias: int) -> str | None:
    return a_iso(datetime.now(UTC) - timedelta(days=dias))


def conocidas(fuente: str, ids: list[str]) -> set[str]:
    """Identificadores ya guardados, para no clasificar dos veces lo mismo."""
    if not ids:
        return set()
    with conexion() as con:
        filas = con.execute(
            "select id_externo from senales where perfil = ? and fuente = ?"
            " and id_externo in (select value from json_each(?))",
            (perfil_activo(), fuente, json.dumps(ids)),
        ).fetchall()
    return {f[0] for f in filas}


def guardar(senales: list[Senal]) -> int:
    """Inserta las nuevas (el ruido también, para no clasificarlo otra vez) y devuelve cuántas."""
    nuevas = 0
    perfil = perfil_activo()
    with conexion() as con:
        for s in senales:
            b = s.bruta
            cur = con.execute(
                "insert into senales (perfil, fuente, id_externo, url, origen, texto, tipo, tema,"
                " publicado) values (?, ?, ?, ?, ?, ?, ?, ?, ?)"
                " on conflict (perfil, fuente, id_externo) do nothing",
                (
                    perfil,
                    b.fuente,
                    b.id_externo,
                    b.url,
                    b.origen,
                    b.texto,
                    s.tipo,
                    s.tema,
                    a_iso(b.publicado),
                ),
            )
            nuevas += cur.rowcount
    return nuevas


def recientes(dias: int = 60, limite: int = 30) -> list[SenalRef]:
    with conexion() as con:
        filas = con.execute(
            "select id, fuente, tipo, tema, texto, url from senales"
            " where perfil = ? and tipo <> 'ruido' and capturada_en >= ?"
            " order by capturada_en desc, id desc limit ?",
            (perfil_activo(), _desde(dias), limite),
        ).fetchall()
    return [SenalRef(*f) for f in filas]


def videos_con_comentarios(dias: int = 90, limite: int = 15) -> list[tuple[str, str]]:
    """(id del vídeo, título) de los vídeos de YouTube de competidores aprobados con más comentarios."""
    with conexion() as con:
        filas = con.execute(
            "select p.id_externo, p.titulo from piezas_vigiladas p"
            " join competidores c on c.id = p.competidor_id"
            " where c.perfil = ? and c.estado = 'aprobado' and p.plataforma = 'youtube'"
            " and p.comentarios > 0"
            " and p.publicado >= ?"
            " order by p.comentarios desc limit ?",
            (perfil_activo(), _desde(dias), limite),
        ).fetchall()
    return [(f[0], f[1]) for f in filas]


def resumen() -> dict[str, int]:
    with lectura() as con:
        por = dict(
            con.execute(
                "select tipo, count(*) from senales where perfil = ? group by tipo",
                (perfil_activo(),),
            ).fetchall()
        )
    return {t: int(por.get(t, 0)) for t in TIPOS}
