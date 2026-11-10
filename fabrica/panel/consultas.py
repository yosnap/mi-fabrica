"""Lecturas de solo lectura que alimentan las páginas de corridas, publicaciones y piezas."""

from typing import Any

from fabrica.estado.repositorio import conexion

POR_PAGINA = 25


def _filas(sql: str, parametros: tuple = ()) -> list[tuple]:
    with conexion() as con:
        return con.execute(sql, parametros).fetchall()


def estado_de(run_id: str) -> str | None:
    """Solo el estado de la corrida: lo que hace falta para decidir si acepta una decisión."""
    filas = _filas("select estado from fabrica.runs where run_id = %s", (run_id,))
    return filas[0][0] if filas else None


def corridas(pagina: int) -> tuple[list[dict], int]:
    """Corridas de más nueva a más antigua, con su título y coste en una sola consulta; y el total."""
    desde = max(pagina - 1, 0) * POR_PAGINA
    filas = _filas(
        "select r.run_id, r.estado, r.iniciado, r.terminado,"
        " (select a.titulo from fabrica.angulos a where a.run_id = r.run_id and a.elegido limit 1),"
        " coalesce((select sum(c.coste_usd) from fabrica.consumo_llm c where c.run_id = r.run_id), 0)"
        " from fabrica.runs r order by r.iniciado desc limit %s offset %s",
        (POR_PAGINA, desde),
    )
    total = _filas("select count(*) from fabrica.runs")[0][0]
    claves = ("id", "estado", "inicio", "fin", "titulo", "coste")
    return [dict(zip(claves, f, strict=True)) for f in filas], int(total)


def corrida(run_id: str) -> dict[str, Any] | None:
    """Todo lo de una corrida con una sola conexión; `None` si no existe."""
    with conexion() as con:

        def filas(sql: str, parametros: tuple) -> list[tuple]:
            return con.execute(sql, parametros).fetchall()

        base = filas(
            "select run_id, estado, iniciado, terminado, nicho from fabrica.runs where run_id = %s",
            (run_id,),
        )
        if not base:
            return None
        r = base[0]
        guion = filas(
            "select hook, teleprompter, qc, aprobado_qc, version from fabrica.guiones"
            " where run_id = %s order by version desc limit 1",
            (run_id,),
        )
        angulo = filas(
            "select titulo, puntuacion from fabrica.angulos where run_id = %s and elegido limit 1",
            (run_id,),
        )
        publicaciones = filas(
            "select red, formato, estado, texto, error from fabrica.publicaciones"
            " where run_id = %s order by formato, red",
            (run_id,),
        )
        archivos = filas(
            "select id, tipo, ruta, bytes from fabrica.artefactos where run_id = %s order by tipo, ruta",
            (run_id,),
        )
        aprobaciones = filas(
            "select decision, canal, decidido_por, decidido_en from fabrica.aprobaciones"
            " where run_id = %s order by decidido_en",
            (run_id,),
        )
        costes = filas(
            "select estacion, coalesce(sum(coste_usd), 0) from fabrica.consumo_llm"
            " where run_id = %s group by estacion order by 2 desc, 1",
            (run_id,),
        )
    return {
        "id": r[0],
        "estado": r[1],
        "inicio": r[2],
        "fin": r[3],
        "nicho": r[4],
        "angulo": {"titulo": angulo[0][0], "puntuacion": angulo[0][1]} if angulo else None,
        "guion": (
            {
                "hook": guion[0][0],
                "texto": guion[0][1],
                "qc": guion[0][2] or {},
                "aprobado_qc": guion[0][3],
                "version": guion[0][4],
            }
            if guion
            else None
        ),
        "publicaciones": [
            {"red": f[0], "formato": f[1], "estado": f[2], "texto": f[3], "error": f[4]}
            for f in publicaciones
        ],
        "archivos": [{"id": f[0], "tipo": f[1], "ruta": f[2], "bytes": f[3]} for f in archivos],
        "aprobaciones": [
            {"decision": f[0], "canal": f[1], "por": f[2], "cuando": f[3]} for f in aprobaciones
        ],
        "costes": [{"estacion": f[0], "coste": f[1]} for f in costes],
    }


def archivo(run_id: str, archivo_id: int) -> tuple[str, str] | None:
    """(tipo, ruta relativa) de un artefacto de esa corrida; `None` si no es de ella."""
    filas = _filas(
        "select tipo, ruta from fabrica.artefactos where id = %s and run_id = %s",
        (archivo_id, run_id),
    )
    return (filas[0][0], filas[0][1]) if filas else None


def publicaciones(estado: str | None, pagina: int) -> tuple[list[dict], int, dict[str, int]]:
    """Publicaciones por estado (o todas), el total de ese filtro y el recuento por estado."""
    donde, par = ("where estado = %s", (estado,)) if estado else ("", ())
    filas = _filas(
        "select id, run_id, red, formato, estado, left(texto, 200), publicado_en, error"
        f" from fabrica.publicaciones {donde} order by id desc limit %s offset %s",
        (*par, POR_PAGINA, max(pagina - 1, 0) * POR_PAGINA),
    )
    total = _filas(f"select count(*) from fabrica.publicaciones {donde}", par)[0][0]
    por_estado = dict(_filas("select estado, count(*) from fabrica.publicaciones group by estado"))
    claves = ("id", "run_id", "red", "formato", "estado", "texto", "publicado", "error")
    return (
        [dict(zip(claves, f, strict=True)) for f in filas],
        int(total),
        {k: int(v) for k, v in por_estado.items()},
    )


def piezas(pagina: int) -> tuple[list[dict], int]:
    """Piezas vigiladas de la competencia, las de más vistas primero."""
    filas = _filas(
        "select c.nombre, p.plataforma, p.titulo, p.url, p.publicado, p.vistas, p.likes, p.comentarios"
        " from fabrica.piezas_vigiladas p join fabrica.competidores c on c.id = p.competidor_id"
        " order by p.vistas desc nulls last, p.id limit %s offset %s",
        (POR_PAGINA, max(pagina - 1, 0) * POR_PAGINA),
    )
    total = _filas("select count(*) from fabrica.piezas_vigiladas")[0][0]
    claves = (
        "competidor",
        "plataforma",
        "titulo",
        "url",
        "publicado",
        "vistas",
        "likes",
        "comentarios",
    )
    return [dict(zip(claves, f, strict=True)) for f in filas], int(total)
