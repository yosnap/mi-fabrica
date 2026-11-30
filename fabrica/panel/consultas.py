"""Lecturas de solo lectura del panel. Todas reciben el perfil y filtran por él: nunca se mezclan perfiles."""

import json
from decimal import Decimal
from typing import Any

from fabrica.estaciones.textos_redes import LIMITES
from fabrica.estado.repositorio import ORDEN_GUION, lectura
from fabrica.estado.valores import a_decimal, de_iso, de_json
from fabrica.guia.cta import vista_previa

POR_PAGINA = 25
ESTADOS_APROBADA = (
    "aprobada",
    "publicando",
    "publicada",
)  # tras aprobar, la guía ya no está pendiente


def _filas(sql: str, parametros: tuple = ()) -> list[tuple]:
    with lectura() as con:
        return con.execute(sql, parametros).fetchall()


def estado_de(perfil: str, run_id: str) -> str | None:
    """Solo el estado de la corrida: lo que hace falta para decidir si acepta una decisión."""
    filas = _filas("select estado from runs where run_id = ? and perfil = ?", (run_id, perfil))
    return filas[0][0] if filas else None


def corridas(perfil: str, pagina: int) -> tuple[list[dict], int]:
    """Corridas de más nueva a más antigua, con su título y coste en una sola consulta; y el total."""
    desde = max(pagina - 1, 0) * POR_PAGINA
    filas = _filas(
        "select r.run_id, r.estado, r.iniciado, r.terminado,"
        " (select a.titulo from angulos a where a.run_id = r.run_id and a.elegido = 1 limit 1),"
        " coalesce((select sum(c.coste_usd) from consumo_llm c where c.run_id = r.run_id), 0)"
        " from runs r where r.perfil = ? order by r.iniciado desc limit ? offset ?",
        (perfil, POR_PAGINA, desde),
    )
    total = _filas("select count(*) from runs where perfil = ?", (perfil,))[0][0]
    return [
        {
            "id": f[0],
            "estado": f[1],
            "inicio": de_iso(f[2]),
            "fin": de_iso(f[3]),
            "titulo": f[4],
            "coste": a_decimal(f[5]),
        }
        for f in filas
    ], int(total)


_CAMPOS = (("entrada", "tokens de entrada"), ("salida", "tokens de salida"), ("coste", "coste"))


def _por_estacion(consumo: list[tuple]) -> list[dict[str, Any]]:
    """Una fila por estación a partir de las agrupadas por estación y modelo.

    Los valores nulos suman cero. `datos` dice, por campo (entrada, salida, coste), si la estación lo informó
    en todas sus peticiones (`completo`), en algunas (`parcial`) o en ninguna (`ninguno`), para no confundir
    un nulo con un cero de verdad; `parciales` nombra los campos informados solo en parte.
    """
    por: dict[str, dict[str, Any]] = {}
    for estacion, modelo, n, t_in, t_out, coste, c_in, c_out, c_coste in consumo:
        e = por.setdefault(
            estacion,
            {"estacion": estacion, "peticiones": 0, "modelos": [], "tokens_entrada": 0,
             "tokens_salida": 0, "coste": Decimal(0), "peticiones_con": [0, 0, 0]},
        )  # fmt: skip
        e["peticiones"] += n
        limpio = (modelo or "").strip()
        if limpio and limpio not in e["modelos"]:
            e["modelos"].append(limpio)
        e["tokens_entrada"] += int(t_in)
        e["tokens_salida"] += int(t_out)
        e["coste"] += a_decimal(coste)
        for i, informadas in enumerate((c_in, c_out, c_coste)):
            e["peticiones_con"][i] += informadas
    for e in por.values():
        e["modelos"].sort()
        con = e.pop("peticiones_con")
        e["datos"] = {
            clave: "completo" if c == e["peticiones"] else "ninguno" if c == 0 else "parcial"
            for (clave, _), c in zip(_CAMPOS, con, strict=True)
        }
        e["incompleto"] = any(v != "completo" for v in e["datos"].values())
        e["parciales"] = [nombre for clave, nombre in _CAMPOS if e["datos"][clave] == "parcial"]
    return sorted(por.values(), key=lambda e: (-e["coste"], e["estacion"]))


def corrida(perfil: str, run_id: str) -> dict[str, Any] | None:
    """Todo lo de una corrida con una sola conexión; `None` si no existe."""
    with lectura() as con:

        def filas(sql: str, parametros: tuple) -> list[tuple]:
            return con.execute(sql, parametros).fetchall()

        base = filas(
            "select run_id, estado, iniciado, terminado, nicho from runs"
            " where run_id = ? and perfil = ?",
            (run_id, perfil),
        )
        if not base:
            return None
        r = base[0]
        guion = filas(
            "select hook, teleprompter, qc, aprobado_qc, version from guiones"
            f" where run_id = ? order by {ORDEN_GUION} limit 1",
            (run_id,),
        )
        angulo = filas(
            "select titulo, puntuacion from angulos where run_id = ? and elegido = 1 limit 1",
            (run_id,),
        )
        publicaciones = filas(
            "select red, formato, estado, texto, error from publicaciones"
            " where run_id = ? order by formato, red",
            (run_id,),
        )
        archivos = filas(
            "select id, tipo, ruta, bytes from artefactos where run_id = ? order by tipo, ruta",
            (run_id,),
        )
        aprobaciones = filas(
            "select decision, canal, decidido_por, decidido_en from aprobaciones"
            " where run_id = ? order by decidido_en",
            (run_id,),
        )
        guia = filas("select almacen, url, error from guias_alojadas where run_id = ?", (run_id,))
        # Una entrega aprobada sin intento de subida se publica sin la línea de la guía.
        guia_ficha = (
            {"url": guia[0][1]} if guia else ({"url": None} if r[1] in ESTADOS_APROBADA else None)
        )
        consumo = filas(
            "select estacion, modelo, count(*), coalesce(sum(tokens_entrada), 0),"
            " coalesce(sum(tokens_salida), 0), coalesce(sum(coste_usd), 0),"
            " count(tokens_entrada), count(tokens_salida), count(coste_usd)"
            " from consumo_llm where run_id = ? group by estacion, modelo",
            (run_id,),
        )
    return {
        "id": r[0],
        "estado": r[1],
        "inicio": de_iso(r[2]),
        "fin": de_iso(r[3]),
        "nicho": r[4],
        "angulo": {"titulo": angulo[0][0], "puntuacion": angulo[0][1]} if angulo else None,
        "guion": (
            {
                "hook": guion[0][0],
                "texto": guion[0][1],
                "qc": de_json(guion[0][2], {}),
                "aprobado_qc": bool(guion[0][3]),
                "version": guion[0][4],
            }
            if guion
            else None
        ),
        "publicaciones": [
            {
                "red": f[0],
                "formato": f[1],
                "estado": f[2],
                "texto": vista_previa(f[3], guia_ficha, LIMITES.get(f[0])),
                "error": f[4],
            }
            for f in publicaciones
        ],
        "archivos": [{"id": f[0], "tipo": f[1], "ruta": f[2], "bytes": f[3]} for f in archivos],
        "aprobaciones": [
            {"decision": f[0], "canal": f[1], "por": f[2], "cuando": de_iso(f[3])}
            for f in aprobaciones
        ],
        "guia_alojada": (
            {"almacen": guia[0][0], "url": guia[0][1], "error": guia[0][2]} if guia else None
        ),
        "costes": _por_estacion(consumo),
    }


def archivo(perfil: str, run_id: str, archivo_id: int) -> tuple[str, str] | None:
    """(tipo, ruta relativa) de un artefacto de esa corrida; `None` si no es de ella."""
    filas = _filas(
        "select a.tipo, a.ruta from artefactos a join runs r on r.run_id = a.run_id"
        " where a.id = ? and a.run_id = ? and r.perfil = ?",
        (archivo_id, run_id, perfil),
    )
    return (filas[0][0], filas[0][1]) if filas else None


def _texto_lista(texto: str | None, url: str | None, alojada: int, aprobada: bool, red: str) -> str:
    """Inicio del texto tal como se publicará, con la guía resuelta, para la lista."""
    guia = {"url": url} if alojada else ({"url": None} if aprobada else None)
    return vista_previa(texto or "", guia, LIMITES.get(red))[:200]


def publicaciones(
    perfil: str, estado: str | None, pagina: int
) -> tuple[list[dict], int, dict[str, int]]:
    """Publicaciones por estado (o todas), el total de ese filtro y el recuento por estado."""
    donde, par = (
        ("where perfil = ? and estado = ?", (perfil, estado))
        if estado
        else ("where perfil = ?", (perfil,))
    )
    filas = _filas(
        "select id, run_id, red, formato, estado, texto, publicado_en, error,"
        " (select url from guias_alojadas g where g.run_id = publicaciones.run_id),"
        " exists (select 1 from guias_alojadas g where g.run_id = publicaciones.run_id),"
        " (select estado from runs r where r.run_id = publicaciones.run_id)"
        f" from publicaciones {donde} order by id desc limit ? offset ?",
        (*par, POR_PAGINA, max(pagina - 1, 0) * POR_PAGINA),
    )
    total = _filas(f"select count(*) from publicaciones {donde}", par)[0][0]
    por_estado = dict(
        _filas(
            "select estado, count(*) from publicaciones where perfil = ? group by estado",
            (perfil,),
        )
    )
    claves = ("id", "run_id", "red", "formato", "estado", "texto", "publicado", "error")
    return (
        [
            dict(
                zip(
                    claves,
                    (
                        *f[:5],
                        _texto_lista(f[5], f[8], f[9], f[10] in ESTADOS_APROBADA, f[2]),
                        de_iso(f[6]),
                        f[7],
                    ),
                    strict=True,
                )
            )
            for f in filas
        ],
        int(total),
        {k: int(v) for k, v in por_estado.items()},
    )


def piezas(perfil: str, pagina: int) -> tuple[list[dict], int]:
    """Piezas vigiladas de la competencia, las de más vistas primero."""
    filas = _filas(
        "select c.nombre, p.plataforma, p.titulo, p.url, p.publicado, p.vistas, p.likes, p.comentarios"
        " from piezas_vigiladas p join competidores c on c.id = p.competidor_id"
        " where p.perfil = ? order by p.vistas desc nulls last, p.id limit ? offset ?",
        (perfil, POR_PAGINA, max(pagina - 1, 0) * POR_PAGINA),
    )
    total = _filas("select count(*) from piezas_vigiladas where perfil = ?", (perfil,))[0][0]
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
    return [dict(zip(claves, (*f[:4], de_iso(f[4]), *f[5:]), strict=True)) for f in filas], int(
        total
    )


def ideas(perfil: str, estado: str | None, pagina: int) -> tuple[list[dict], int, dict[str, int]]:
    """Ideas con las piezas de la competencia y las señales que las respaldan, todo con una conexión."""
    donde, par = (
        ("where perfil = ? and estado = ?", (perfil, estado))
        if estado
        else ("where perfil = ?", (perfil,))
    )
    with lectura() as con:
        filas = con.execute(
            "select id, titulo, gancho, por_que_funciona, encaje, oferta, puntuacion, piezas, senales,"
            " estado, run_id, creada_en from ideas"
            f" {donde} order by (estado = 'propuesta') desc, puntuacion desc, id limit ? offset ?",
            (*par, POR_PAGINA, max(pagina - 1, 0) * POR_PAGINA),
        ).fetchall()
        total = con.execute(f"select count(*) from ideas {donde}", par).fetchone()[0]
        por_estado = dict(
            con.execute(
                "select estado, count(*) from ideas where perfil = ? group by estado",
                (perfil,),
            ).fetchall()
        )
        listas = [(de_json(f[7], []), de_json(f[8], [])) for f in filas]
        ids_piezas = sorted({i for piezas_f, _ in listas for i in piezas_f})
        ids_senales = sorted({i for _, senales_f in listas for i in senales_f})
        piezas = (
            {
                f[0]: f[1:]
                for f in con.execute(
                    "select p.id, p.titulo, p.url, c.nombre from piezas_vigiladas p"
                    " join competidores c on c.id = p.competidor_id"
                    " where p.id in (select value from json_each(?)) and p.perfil = ?",
                    (json.dumps(ids_piezas), perfil),
                ).fetchall()
            }
            if ids_piezas
            else {}
        )
        senales = (
            {
                f[0]: f[1:]
                for f in con.execute(
                    "select id, substr(texto, 1, 160), url, tipo from senales"
                    " where id in (select value from json_each(?)) and perfil = ?",
                    (json.dumps(ids_senales), perfil),
                ).fetchall()
            }
            if ids_senales
            else {}
        )
    resultado = []
    claves = ("id", "titulo", "gancho", "por_que", "encaje", "oferta", "puntuacion")
    for f, (ids_p, ids_s) in zip(filas, listas, strict=True):
        d = dict(zip(claves, f[:7], strict=True))
        d.update(estado=f[9], run_id=f[10], creada=de_iso(f[11]))
        d["piezas"] = [
            {"titulo": piezas[i][0], "url": piezas[i][1], "competidor": piezas[i][2]}
            for i in ids_p
            if i in piezas
        ]
        d["senales"] = [
            {"texto": senales[i][0], "url": senales[i][1], "tipo": senales[i][2]}
            for i in ids_s
            if i in senales
        ]
        resultado.append(d)
    return resultado, int(total), {k: int(v) for k, v in por_estado.items()}


def idea(perfil: str, idea_id: int) -> dict | None:
    """Solo lo que hace falta para confirmar una acción sobre una idea."""
    filas = _filas(
        "select id, titulo, estado from ideas where id = ? and perfil = ?",
        (idea_id, perfil),
    )
    return dict(zip(("id", "titulo", "estado"), filas[0], strict=True)) if filas else None


TIPOS_SENAL = ("necesidad", "queja", "aprendizaje", "tendencia", "ruido")


def senales(perfil: str, tipo: str | None, pagina: int) -> tuple[list[dict], int, dict[str, int]]:
    """Señales del mercado por tipo (o todas menos el ruido), el total de ese filtro y el recuento por tipo."""
    donde, par = (
        ("where perfil = ? and tipo = ?", (perfil, tipo))
        if tipo
        else ("where perfil = ? and tipo <> 'ruido'", (perfil,))
    )
    with lectura() as con:
        filas = con.execute(
            "select id, fuente, url, origen, substr(texto, 1, 400), tipo, tema, publicado, capturada_en"
            f" from senales {donde} order by coalesce(publicado, capturada_en) desc, id desc"
            " limit ? offset ?",
            (*par, POR_PAGINA, max(pagina - 1, 0) * POR_PAGINA),
        ).fetchall()
        total = con.execute(f"select count(*) from senales {donde}", par).fetchone()[0]
        por_tipo = dict(
            con.execute(
                "select tipo, count(*) from senales where perfil = ? group by tipo",
                (perfil,),
            ).fetchall()
        )
    claves = ("id", "fuente", "url", "origen", "texto", "tipo", "tema", "publicado", "capturada")
    return (
        [dict(zip(claves, (*f[:7], de_iso(f[7]), de_iso(f[8])), strict=True)) for f in filas],
        int(total),
        {k: int(v) for k, v in por_tipo.items()},
    )


def competidores(perfil: str) -> list[dict]:
    """Competidores del perfil con su motivo y, si hay piezas, cuántas y su media de vistas."""
    filas = _filas(
        "select c.id, c.plataforma, c.nombre, c.url, c.estado, coalesce(c.motivo, ''),"
        " count(p.id), avg(p.vistas), max(p.publicado)"
        " from competidores c left join piezas_vigiladas p on p.competidor_id = c.id"
        " where c.perfil = ? group by c.id order by c.plataforma, c.id",
        (perfil,),
    )
    claves = ("id", "plataforma", "nombre", "url", "estado", "motivo", "piezas", "media", "ultima")
    return [dict(zip(claves, (*f[:8], de_iso(f[8])), strict=True)) for f in filas]
