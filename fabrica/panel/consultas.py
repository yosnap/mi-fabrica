"""Lecturas de solo lectura del panel. Todas reciben el perfil y filtran por él: nunca se mezclan perfiles."""

from typing import Any

from fabrica.estado.repositorio import ORDEN_GUION, conexion

POR_PAGINA = 25


def _filas(sql: str, parametros: tuple = ()) -> list[tuple]:
    with conexion() as con:
        return con.execute(sql, parametros).fetchall()


def estado_de(perfil: str, run_id: str) -> str | None:
    """Solo el estado de la corrida: lo que hace falta para decidir si acepta una decisión."""
    filas = _filas(
        "select estado from fabrica.runs where run_id = %s and perfil = %s", (run_id, perfil)
    )
    return filas[0][0] if filas else None


def corridas(perfil: str, pagina: int) -> tuple[list[dict], int]:
    """Corridas de más nueva a más antigua, con su título y coste en una sola consulta; y el total."""
    desde = max(pagina - 1, 0) * POR_PAGINA
    filas = _filas(
        "select r.run_id, r.estado, r.iniciado, r.terminado,"
        " (select a.titulo from fabrica.angulos a where a.run_id = r.run_id and a.elegido limit 1),"
        " coalesce((select sum(c.coste_usd) from fabrica.consumo_llm c where c.run_id = r.run_id), 0)"
        " from fabrica.runs r where r.perfil = %s order by r.iniciado desc limit %s offset %s",
        (perfil, POR_PAGINA, desde),
    )
    total = _filas("select count(*) from fabrica.runs where perfil = %s", (perfil,))[0][0]
    claves = ("id", "estado", "inicio", "fin", "titulo", "coste")
    return [dict(zip(claves, f, strict=True)) for f in filas], int(total)


def corrida(perfil: str, run_id: str) -> dict[str, Any] | None:
    """Todo lo de una corrida con una sola conexión; `None` si no existe."""
    with conexion() as con:

        def filas(sql: str, parametros: tuple) -> list[tuple]:
            return con.execute(sql, parametros).fetchall()

        base = filas(
            "select run_id, estado, iniciado, terminado, nicho from fabrica.runs"
            " where run_id = %s and perfil = %s",
            (run_id, perfil),
        )
        if not base:
            return None
        r = base[0]
        guion = filas(
            "select hook, teleprompter, qc, aprobado_qc, version from fabrica.guiones"
            f" where run_id = %s order by {ORDEN_GUION} limit 1",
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


def archivo(perfil: str, run_id: str, archivo_id: int) -> tuple[str, str] | None:
    """(tipo, ruta relativa) de un artefacto de esa corrida; `None` si no es de ella."""
    filas = _filas(
        "select a.tipo, a.ruta from fabrica.artefactos a join fabrica.runs r on r.run_id = a.run_id"
        " where a.id = %s and a.run_id = %s and r.perfil = %s",
        (archivo_id, run_id, perfil),
    )
    return (filas[0][0], filas[0][1]) if filas else None


def publicaciones(
    perfil: str, estado: str | None, pagina: int
) -> tuple[list[dict], int, dict[str, int]]:
    """Publicaciones por estado (o todas), el total de ese filtro y el recuento por estado."""
    donde, par = (
        ("where perfil = %s and estado = %s", (perfil, estado))
        if estado
        else ("where perfil = %s", (perfil,))
    )
    filas = _filas(
        "select id, run_id, red, formato, estado, left(texto, 200), publicado_en, error"
        f" from fabrica.publicaciones {donde} order by id desc limit %s offset %s",
        (*par, POR_PAGINA, max(pagina - 1, 0) * POR_PAGINA),
    )
    total = _filas(f"select count(*) from fabrica.publicaciones {donde}", par)[0][0]
    por_estado = dict(
        _filas(
            "select estado, count(*) from fabrica.publicaciones where perfil = %s group by estado",
            (perfil,),
        )
    )
    claves = ("id", "run_id", "red", "formato", "estado", "texto", "publicado", "error")
    return (
        [dict(zip(claves, f, strict=True)) for f in filas],
        int(total),
        {k: int(v) for k, v in por_estado.items()},
    )


def piezas(perfil: str, pagina: int) -> tuple[list[dict], int]:
    """Piezas vigiladas de la competencia, las de más vistas primero."""
    filas = _filas(
        "select c.nombre, p.plataforma, p.titulo, p.url, p.publicado, p.vistas, p.likes, p.comentarios"
        " from fabrica.piezas_vigiladas p join fabrica.competidores c on c.id = p.competidor_id"
        " where p.perfil = %s order by p.vistas desc nulls last, p.id limit %s offset %s",
        (perfil, POR_PAGINA, max(pagina - 1, 0) * POR_PAGINA),
    )
    total = _filas("select count(*) from fabrica.piezas_vigiladas where perfil = %s", (perfil,))[0][
        0
    ]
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


def ideas(perfil: str, estado: str | None, pagina: int) -> tuple[list[dict], int, dict[str, int]]:
    """Ideas con las piezas de la competencia y las señales que las respaldan, todo con una conexión."""
    donde, par = (
        ("where perfil = %s and estado = %s", (perfil, estado))
        if estado
        else ("where perfil = %s", (perfil,))
    )
    with conexion() as con:
        filas = con.execute(
            "select id, titulo, gancho, por_que_funciona, encaje, oferta, puntuacion, piezas, senales,"
            " estado, run_id, creada_en from fabrica.ideas"
            f" {donde} order by (estado = 'propuesta') desc, puntuacion desc, id limit %s offset %s",
            (*par, POR_PAGINA, max(pagina - 1, 0) * POR_PAGINA),
        ).fetchall()
        total = con.execute(f"select count(*) from fabrica.ideas {donde}", par).fetchone()[0]
        por_estado = dict(
            con.execute(
                "select estado, count(*) from fabrica.ideas where perfil = %s group by estado",
                (perfil,),
            ).fetchall()
        )
        ids_piezas = sorted({i for f in filas for i in (f[7] or [])})
        ids_senales = sorted({i for f in filas for i in (f[8] or [])})
        piezas = (
            {
                f[0]: f[1:]
                for f in con.execute(
                    "select p.id, p.titulo, p.url, c.nombre from fabrica.piezas_vigiladas p"
                    " join fabrica.competidores c on c.id = p.competidor_id"
                    " where p.id = any(%s) and p.perfil = %s",
                    (ids_piezas, perfil),
                ).fetchall()
            }
            if ids_piezas
            else {}
        )
        senales = (
            {
                f[0]: f[1:]
                for f in con.execute(
                    "select id, left(texto, 160), url, tipo from fabrica.senales"
                    " where id = any(%s) and perfil = %s",
                    (ids_senales, perfil),
                ).fetchall()
            }
            if ids_senales
            else {}
        )
    resultado = []
    claves = ("id", "titulo", "gancho", "por_que", "encaje", "oferta", "puntuacion")
    for f in filas:
        d = dict(zip(claves, f[:7], strict=True))
        d.update(estado=f[9], run_id=f[10], creada=f[11])
        d["piezas"] = [
            {"titulo": piezas[i][0], "url": piezas[i][1], "competidor": piezas[i][2]}
            for i in (f[7] or [])
            if i in piezas
        ]
        d["senales"] = [
            {"texto": senales[i][0], "url": senales[i][1], "tipo": senales[i][2]}
            for i in (f[8] or [])
            if i in senales
        ]
        resultado.append(d)
    return resultado, int(total), {k: int(v) for k, v in por_estado.items()}


def idea(perfil: str, idea_id: int) -> dict | None:
    """Solo lo que hace falta para confirmar una acción sobre una idea."""
    filas = _filas(
        "select id, titulo, estado from fabrica.ideas where id = %s and perfil = %s",
        (idea_id, perfil),
    )
    return dict(zip(("id", "titulo", "estado"), filas[0], strict=True)) if filas else None


TIPOS_SENAL = ("necesidad", "queja", "aprendizaje", "tendencia", "ruido")


def senales(perfil: str, tipo: str | None, pagina: int) -> tuple[list[dict], int, dict[str, int]]:
    """Señales del mercado por tipo (o todas menos el ruido), el total de ese filtro y el recuento por tipo."""
    donde, par = (
        ("where perfil = %s and tipo = %s", (perfil, tipo))
        if tipo
        else ("where perfil = %s and tipo <> 'ruido'", (perfil,))
    )
    with conexion() as con:
        filas = con.execute(
            "select id, fuente, url, origen, left(texto, 400), tipo, tema, publicado, capturada_en"
            f" from fabrica.senales {donde} order by coalesce(publicado, capturada_en) desc, id desc"
            " limit %s offset %s",
            (*par, POR_PAGINA, max(pagina - 1, 0) * POR_PAGINA),
        ).fetchall()
        total = con.execute(f"select count(*) from fabrica.senales {donde}", par).fetchone()[0]
        por_tipo = dict(
            con.execute(
                "select tipo, count(*) from fabrica.senales where perfil = %s group by tipo",
                (perfil,),
            ).fetchall()
        )
    claves = ("id", "fuente", "url", "origen", "texto", "tipo", "tema", "publicado", "capturada")
    return (
        [dict(zip(claves, f, strict=True)) for f in filas],
        int(total),
        {k: int(v) for k, v in por_tipo.items()},
    )


def competidores(perfil: str) -> list[dict]:
    """Competidores del perfil con su motivo y, si hay piezas, cuántas y su media de vistas."""
    filas = _filas(
        "select c.id, c.plataforma, c.nombre, c.url, c.estado, coalesce(c.motivo, ''),"
        " count(p.id), avg(p.vistas)::float8, max(p.publicado)"
        " from fabrica.competidores c left join fabrica.piezas_vigiladas p on p.competidor_id = c.id"
        " where c.perfil = %s group by c.id order by c.plataforma, c.id",
        (perfil,),
    )
    claves = ("id", "plataforma", "nombre", "url", "estado", "motivo", "piezas", "media", "ultima")
    return [dict(zip(claves, f, strict=True)) for f in filas]
