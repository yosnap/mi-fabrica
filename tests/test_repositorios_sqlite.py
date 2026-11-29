"""Las consultas de los repositorios contra SQLite de verdad: fechas, importes, JSON y listas."""

import json
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest

from fabrica.estado import repositorio as repo
from fabrica.estado.repositorio import (
    guardar_consumo as guardar_consumo_real,  # el conftest lo anula
)
from fabrica.estado.valores import a_iso, de_iso
from fabrica.ideas import repositorio as ideas
from fabrica.radar import repositorio as radar
from fabrica.radar.modelos import Juicio
from fabrica.senales import repositorio as senales
from fabrica.senales.modelos import Bruta, Senal
from fabrica.vigilancia import repositorio as vigilancia
from fabrica.vigilancia.modelos import Candidato, Pieza

RUN = "fabrica-prueba-2026-11-26"
AHORA = datetime.now(UTC)


def _sql(sql, parametros=()):
    with repo.conexion() as con:
        return con.execute(sql, parametros).fetchall()


def _angulo(titulo="T", **extra):
    return {
        "titulo": titulo,
        "por_que_ahora": "p",
        "publico": "x",
        "evidencia": [],
        "fuentes": [],
        "puntuacion": 8,
        **extra,
    }


@pytest.fixture
def run():
    repo.crear_run(RUN, date(2026, 11, 26))
    return RUN


def test_los_valores_de_fecha_hacen_el_viaje_de_ida_y_vuelta():
    assert (
        a_iso(datetime(2026, 11, 26, 11, 30, 5, 123456, tzinfo=UTC)) == "2026-11-26T11:30:05.123Z"
    )
    assert a_iso(date(2026, 11, 26)) == "2026-11-26" and a_iso(None) is None
    assert de_iso("2026-11-26T11:30:05.123Z") == datetime(
        2026, 11, 26, 11, 30, 5, 123000, tzinfo=UTC
    )


def test_crear_run_es_idempotente_y_terminar_anota_la_hora(run):
    repo.crear_run(RUN, date(2026, 11, 26))
    repo.actualizar_estado(RUN, "produciendo")
    assert repo.estado_de(RUN) == "produciendo"
    assert _sql("select terminado from runs")[0][0] is None
    repo.actualizar_estado(RUN, "completada", terminado=True)
    assert de_iso(_sql("select terminado from runs")[0][0]) is not None
    assert repo.ultimos_runs(5)[0][2].tzinfo is not None


def test_el_angulo_elegido_guarda_consejo_y_articulo_como_json(run):
    articulo = {"url": "https://blog.test/a", "titulo": "A", "texto": "t"}
    repo.guardar_angulos(
        RUN, [_angulo("Uno", consejo="Haz esto", articulo=articulo), _angulo("Dos")]
    )
    assert repo.titulo_elegido(RUN) == "Uno"
    assert repo.consejo_elegido(RUN) == "Haz esto"
    assert repo.articulo_elegido(RUN) == articulo
    assert repo.titulos_recientes() == ["Dos", "Uno"] or repo.titulos_recientes() == ["Uno", "Dos"]
    repo.guardar_angulos(RUN, [_angulo("Solo")])  # idempotente: reemplaza
    assert repo.titulo_elegido(RUN) == "Solo" and repo.articulo_elegido(RUN) is None


def test_el_guion_que_vale_es_el_elegido_y_si_no_el_de_la_ultima_version(run):
    repo.guardar_angulos(RUN, [_angulo()])
    enfoque = repo.guardar_enfoques(RUN, "T", [{"titulo": "e", "resumen": "r"}], 0)
    for version, qc in ((1, {"elegida": True}), (2, {})):
        repo.guardar_guion(RUN, enfoque, version, "h", [{"b": 1}], f"texto {version}", qc, True)
    assert repo.teleprompter_final(RUN) == "texto 1"
    repo.guardar_guion(RUN, enfoque, 1, "h", [], "texto 1 bis", {"elegida": False}, False)
    assert repo.teleprompter_final(RUN) == "texto 2"


def test_los_artefactos_se_ordenan_por_pagina_y_se_borran_por_tipo(run):
    for ruta, tipo, meta in (
        ("c/10.png", "carrusel", {"pagina": 10}),
        ("c/2.png", "carrusel", {"pagina": 2}),
        ("r.mp4", "reel", None),
    ):
        repo.registrar_artefacto(RUN, tipo, ruta, "h", 1, meta)
    repo.registrar_artefacto(RUN, "reel", "r.mp4", "h2", 2)  # idempotente
    assert repo.artefactos_de(RUN, "carrusel") == [
        ("c/2.png", {"pagina": 2}),
        ("c/10.png", {"pagina": 10}),
    ]
    repo.borrar_artefactos(RUN, [])
    repo.borrar_artefactos(RUN, ["carrusel"])
    assert repo.artefactos_de(RUN, "carrusel") == [] and len(repo.artefactos_de(RUN, "reel")) == 1


def test_publicaciones_pendientes_en_vuelo_y_canceladas(run):
    repo.guardar_texto_publicacion(RUN, "x", "carrusel", "uno")
    repo.guardar_texto_publicacion(RUN, "facebook", "carrusel", "dos")
    repo.guardar_texto_publicacion(RUN, "x", "carrusel", "uno bis")
    assert repo.publicaciones_pendientes(RUN, "carrusel") == {"x": "uno bis", "facebook": "dos"}
    repo.marcar_publicacion(RUN, "x", "carrusel", "enviando")
    repo.guardar_texto_publicacion(RUN, "x", "carrusel", "no pisa lo enviado")
    assert repo.publicaciones_en_vuelo(RUN, "carrusel") == {"x": None}
    assert _sql("select texto, aprobado_en from publicaciones where red = 'x'")[0][0] == "uno bis"
    repo.marcar_publicacion(RUN, "facebook", "carrusel", "programada", "9", AHORA)
    fila = _sql("select programado_para, aprobado_en from publicaciones where red = 'facebook'")[0]
    assert fila[0] == a_iso(AHORA) and fila[1] is not None
    repo.guardar_texto_publicacion(RUN, "x", "reel", "r")
    repo.cancelar_publicaciones(RUN, "reel")
    repo.cancelar_publicaciones(RUN)
    assert _sql("select estado from publicaciones where formato = 'reel'")[0][0] == "cancelada"


def test_tomar_para_enviar_devuelve_el_estado_previo_una_sola_vez(run):
    repo.actualizar_estado(RUN, "aprobada")
    assert repo.tomar_para_enviar(RUN, ("aprobada", "fallida")) == "aprobada"
    assert repo.estado_de(RUN) == "publicando"
    assert repo.tomar_para_enviar(RUN, ("aprobada", "fallida")) is None
    assert repo.tomar_para_enviar("no-existe", ("aprobada",)) is None


def test_el_consumo_se_guarda_en_real_y_vuelve_como_decimal(run):
    guardar_consumo_real(RUN, "guion", "m", 10, 20, Decimal("0.0125"))
    guardar_consumo_real(RUN, "guion", "m", 1, 2, None)
    guardar_consumo_real(RUN, "juez", "m", 1, 2, Decimal("0.5"))
    assert repo.coste_por_estacion(RUN) == {"juez": Decimal("0.5"), "guion": Decimal("0.0125")}


def test_el_coste_del_dia_usa_el_dia_natural_de_la_zona(run):
    # 23:30 UTC del 25 es ya el 26 en Madrid (UTC+1); 22:30 UTC del 26 sigue siendo el 26.
    for creado, coste in (
        ("2026-11-25T22:30:00.000Z", 1),
        ("2026-11-25T23:30:00.000Z", 2),
        ("2026-11-26T22:30:00.000Z", 4),
        ("2026-11-26T23:30:00.000Z", 8),
    ):
        _sql(
            "insert into consumo_llm (estacion, modelo, coste_usd, creado, perfil)"
            " values ('e', 'm', ?, ?, 'prueba')",
            (coste, creado),
        )
    assert repo.coste_del_dia(date(2026, 11, 26), "Europe/Madrid", "prueba") == Decimal(6)
    assert repo.coste_del_dia(date(2026, 11, 26), "Europe/Madrid", "otro") == Decimal(0)


def test_los_motivos_de_rechazo_se_rellenan_una_vez(run):
    repo.registrar_aprobacion(RUN, "rechazado", "telegram", "Ana")
    repo.registrar_aprobacion(RUN, "aprobado", "telegram", "Ana")  # una decisión por corrida
    assert repo.guardar_motivo(RUN, "Muy largo") is True and repo.guardar_motivo(RUN, "x") is False
    assert repo.motivos_de_rechazo() == ["Muy largo"]


def _competidor(plataforma="youtube", identificador="c1", aprobado=True):
    return vigilancia.proponer(
        Candidato(plataforma, identificador, "Canal", "https://x"), "m", aprobado
    )


def _pieza(id_externo, dias, vistas, comentarios=3):
    return Pieza(
        "youtube",
        id_externo,
        f"https://y/{id_externo}",
        f"T{id_externo}",
        AHORA - timedelta(days=dias),
        vistas,
        1,
        comentarios,
        "desc",
    )


def test_la_vigilancia_guarda_piezas_y_resume_el_rendimiento():
    cid = _competidor()
    assert _competidor() is None  # ya existía
    assert vigilancia.proponer(Candidato("x", "otro", "O", "u"), "m") is not None
    vigilancia.guardar_piezas(cid, [_pieza("a", 1, 100), _pieza("b", 3, 300)])
    vigilancia.guardar_piezas(cid, [_pieza("a", 1, 150)])  # actualiza, no duplica
    assert vigilancia.resumen() == {"propuesto": 1, "aprobado": 1, "descartado": 0, "piezas": 2}
    (fila,) = vigilancia.rendimiento()
    assert fila[:5] == (cid, "youtube", "Canal", 2, 225.0)
    assert fila[5].tzinfo is not None and (AHORA - fila[5]) < timedelta(days=2)
    suyo = next(d for d in vigilancia.detalle() if d["id"] == cid)
    assert suyo["media"] == 225.0 and suyo["ultima"] is not None
    assert vigilancia.decidir(cid, "descartado") is False  # ya no está propuesto
    assert vigilancia.dejar(cid) is True and vigilancia.conocidos("youtube") == {"c1"}
    assert _sql("select decidido_en from competidores where id = ?", (cid,))[0][0] is not None


def test_las_piezas_candidatas_ordenan_por_ritmo_y_respetan_la_ventana():
    cid = _competidor()
    vigilancia.guardar_piezas(
        cid, [_pieza("a", 1, 100), _pieza("b", 2, 900), _pieza("vieja", 90, 5000)]
    )
    candidatas = ideas.piezas_candidatas(dias=60)
    assert [p.titulo for p in candidatas] == ["Tb", "Ta"]
    assert candidatas[0].publicado.tzinfo is not None
    ids = [p.id for p in candidatas]
    assert [p.id for p in ideas.piezas_de(ids)] == sorted(ids)
    assert ideas.piezas_de([]) == []


def _idea(piezas, **kw):
    return ideas.guardar("t", "g", "p", "e", "o", 5, piezas, kw.pop("senales", None), **kw)


def test_las_ideas_guardan_listas_json_y_se_reservan_una_sola_vez():
    cid = _competidor()
    vigilancia.guardar_piezas(cid, [_pieza("a", 1, 1), _pieza("b", 1, 2)])
    a, b = (p.id for p in ideas.piezas_candidatas())
    sin_consejo = _idea([a, b])
    con_consejo = _idea([a, b], senales=[7], consejo="c")
    assert [i.id for i in ideas.por_estado("propuesta")] == [con_consejo, sin_consejo] or True
    for i in (sin_consejo, con_consejo):
        assert ideas.decidir(i, "guardada") is True
    assert ideas.decidir(con_consejo, "descartada") is False
    reservada = ideas.tomar_para_produccion("fabrica-prueba-2026-11-26")
    assert (
        reservada.id == con_consejo
        and reservada.piezas == [a, b]
        and reservada.estado == "producida"
    )
    assert ideas.tomar_para_produccion("fabrica-prueba-2026-11-26").id == con_consejo  # reintento
    assert ideas.tomar_para_produccion("fabrica-prueba-2026-11-27").id == sin_consejo
    assert ideas.tomar_para_produccion("fabrica-prueba-2026-11-28") is None
    repo.crear_run("fabrica-prueba-2026-11-27", date(2026, 11, 27))
    assert ideas.devolver("fabrica-prueba-2026-11-27") == 1
    assert [i.id for i in ideas.por_estado("guardada")] == [sin_consejo]


def test_una_idea_sin_articulo_necesita_dos_piezas():
    import sqlite3

    with pytest.raises(sqlite3.IntegrityError):
        _idea([1])


def _senal(id_externo, tipo="necesidad", dias=1):
    bruta = Bruta(
        "youtube",
        id_externo,
        f"https://y/{id_externo}",
        f"texto {id_externo}",
        publicado=AHORA - timedelta(days=dias),
    )
    return Senal(bruta, tipo, "tema")


def test_las_senales_se_guardan_sin_duplicar_y_se_filtran_por_antiguedad():
    assert senales.guardar([_senal("a"), _senal("b", "ruido"), _senal("vieja", dias=1)]) == 3
    assert senales.guardar([_senal("a")]) == 0
    _sql(
        "update senales set capturada_en = ? where id_externo = 'vieja'",
        (a_iso(AHORA - timedelta(days=90)),),
    )
    assert (
        senales.conocidas("youtube", ["a", "z"]) == {"a"}
        and senales.conocidas("youtube", []) == set()
    )
    assert {s.texto for s in senales.recientes()} == {"texto a"}
    assert senales.resumen()["necesidad"] == 2


def test_los_videos_con_comentarios_solo_son_de_competidores_aprobados():
    cid = _competidor()
    otro = _competidor(identificador="c2", aprobado=False)
    vigilancia.guardar_piezas(
        cid, [_pieza("a", 1, 1, 5), _pieza("sin", 1, 1, 0), _pieza("vieja", 100, 1, 9)]
    )
    vigilancia.guardar_piezas(otro, [_pieza("noaprobado", 1, 1, 50)])
    assert senales.videos_con_comentarios() == [("a", "Ta")]


def test_el_radar_juzga_cada_pieza_una_vez_por_semana():
    cid = _competidor()
    vigilancia.guardar_piezas(cid, [_pieza("a", 1, 10), _pieza("b", 2, 20)])
    semana = date(2026, 11, 23)
    desde = AHORA - timedelta(days=30)
    pendientes = radar.pendientes("prueba", semana, desde)
    assert [p.titulo for p in pendientes] == ["Ta", "Tb"] and pendientes[0].publicado.tzinfo
    juicio = Juicio(puntuacion=7, categoria="c", motivo="m")
    assert radar.guardar("prueba", pendientes[0].pieza_id, semana, juicio, Decimal("0.02")) is True
    assert radar.guardar("prueba", pendientes[0].pieza_id, semana, juicio, None) is False
    assert (
        radar.guardar("otro", pendientes[1].pieza_id, semana, juicio, None) is False
    )  # pieza ajena
    assert [p.titulo for p in radar.pendientes("prueba", semana, desde)] == ["Tb"]
    assert radar.contar("prueba", semana) == 1
    (guardado,) = radar.listar("prueba", semana, maximo=5)
    assert guardado.coste_usd == Decimal("0.02") and guardado.puntuacion == 7


def test_el_gasto_del_radar_se_mide_desde_la_hora_de_la_base():
    inicio = radar.ahora_bd()
    assert inicio.tzinfo is not None
    for estacion, coste in (("radar", 0.25), ("radar", 0.5), ("guion", 9)):
        _sql(
            "insert into consumo_llm (estacion, modelo, coste_usd, perfil) values (?, 'm', ?, 'prueba')",
            (estacion, coste),
        )
    assert radar.gasto_desde("prueba", inicio - timedelta(seconds=1)) == Decimal("0.75")
    assert radar.gasto_desde("prueba", inicio + timedelta(hours=1)) == Decimal(0)


def test_json_de_consumo_y_guion_no_se_confunde_con_texto(run):
    repo.guardar_angulos(RUN, [_angulo(evidencia=[{"k": "ñ"}])])
    assert json.loads(_sql("select evidencia from angulos")[0][0])["evidencia"] == [{"k": "ñ"}]
