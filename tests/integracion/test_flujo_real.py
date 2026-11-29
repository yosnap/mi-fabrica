"""Flujo completo contra un SQLite temporal (la base y la orquestación son reales).

Usa corridas con prefijo 'prueba-' y borra sus filas al terminar.
"""

import uuid
from datetime import date

import pytest
from dbos import DBOS, SetWorkflowID

from fabrica.estado.repositorio import conexion
from fabrica.orquestacion.eventos import TEMA_APROBACION, mensaje_aprobacion

ANGULO = {
    "titulo": "Ángulo de prueba",
    "por_que_ahora": "motivo",
    "publico": "principiantes",
    "evidencia": ["dato"],
    "fuentes": ["https://a.test/1"],
    "puntuacion": 8,
}


@pytest.fixture(scope="module")
def dbos_activo():
    """Activa DBOS y sustituye por valores fijos los pasos que gastan dinero o escriben a Telegram.

    La base de datos y la orquestación son reales; el contenido de las estaciones se prueba en los
    tests unitarios.
    """
    from fabrica.orquestacion import flujo
    from fabrica.orquestacion.arranque import iniciar_dbos

    parches = pytest.MonkeyPatch()
    parches.setattr(flujo, "elegir_idea", lambda run_id: ANGULO)
    parches.setattr(
        flujo,
        "escribir_guion",
        lambda run_id, angulo: {
            "hook": "h",
            "aprobado": True,
            "version": 1,
            "notas": {"gancho": 8},
            "problemas": [],
            "enfoque": "e",
        },
    )
    parches.setattr(
        flujo,
        "producir_carrusel",
        lambda run_id: {"diapositivas": 7, "rutas": [], "pie_de_post": "p", "textos": ["t"]},
    )
    parches.setattr(
        flujo, "producir_textos", lambda run_id, titulo, pie, diapositivas: {"x": "texto"}
    )
    parches.setattr(flujo, "enviar_mensaje", lambda run_id, texto: False)
    parches.setattr(
        flujo, "_reel_no_fatal", lambda run_id, consejo=None: None
    )  # el reel se prueba aparte
    parches.setattr(
        flujo,
        "publicar",
        lambda run_id, titulo: {"modo": "borrador", "ok": [], "fallidas": {}, "inciertas": []},
    )
    parches.setattr(
        flujo, "producir_miniaturas", lambda run_id, titulo: {"rutas": [], "resumen": "r"}
    )
    parches.setattr(
        flujo, "producir_guia", lambda run_id, titulo, fuentes: {"ruta": "x.pdf", "titulo": "g"}
    )
    parches.setattr(flujo, "enviar_documento", lambda run_id, ruta, texto: False)
    parches.setattr(flujo, "enviar_album", lambda run_id, rutas: False)
    parches.setattr(flujo, "pedir_aprobacion", lambda run_id, resumen, con_video=False: False)
    iniciar_dbos()
    yield
    DBOS.destroy()
    parches.undo()


@pytest.fixture
def run_id():
    rid = f"fabrica-prueba-{date.today()}-{uuid.uuid4().hex[:8]}"
    yield rid
    with conexion() as con:
        con.execute("delete from runs where run_id = ?", (rid,))


def estado_y_decisiones(rid: str):
    with conexion() as con:
        estado = con.execute("select estado from runs where run_id = ?", (rid,)).fetchone()
        decisiones = con.execute(
            "select decision, canal, decidido_por from aprobaciones where run_id = ?",
            (rid,),
        ).fetchall()
    return estado[0], [tuple(d) for d in decisiones]


def lanzar(rid: str):
    from fabrica.orquestacion.flujo import corre_la_fabrica

    with SetWorkflowID(rid):
        return DBOS.start_workflow(corre_la_fabrica, rid, date.today().isoformat())


def test_aprobacion_completa_el_run(dbos_activo, run_id):
    h = lanzar(run_id)
    DBOS.send(run_id, mensaje_aprobacion("aprobado", "Paulo", "telegram"), TEMA_APROBACION)
    assert h.get_result() == "aprobado"
    assert estado_y_decisiones(run_id) == ("aprobada", [("aprobado", "telegram", "Paulo")])


def test_rechazo_archiva_el_run(dbos_activo, run_id):
    h = lanzar(run_id)
    DBOS.send(run_id, mensaje_aprobacion("rechazado", "Paulo", "cli"), TEMA_APROBACION)
    assert h.get_result() == "rechazado"
    assert estado_y_decisiones(run_id)[0] == "archivada"


def test_lanzar_dos_veces_el_mismo_run_no_duplica(dbos_activo, run_id):
    h1, h2 = lanzar(run_id), lanzar(run_id)
    DBOS.send(run_id, mensaje_aprobacion("aprobado", "Paulo", "cli"), TEMA_APROBACION)
    assert h1.get_result() == h2.get_result() == "aprobado"
    assert len(estado_y_decisiones(run_id)[1]) == 1


def test_persistencia_de_angulos_enfoques_y_guiones(run_id):
    from fabrica.estado import repositorio as repo

    repo.crear_run(run_id, date.today())
    repo.guardar_angulos(run_id, [ANGULO, {**ANGULO, "titulo": "Otro", "puntuacion": 5}])
    enfoques = [{"titulo": f"E{i}", "resumen": "r"} for i in range(3)]
    for _ in range(2):  # repetir el paso no debe duplicar nada
        id_hoy = repo.guardar_enfoques(run_id, ANGULO["titulo"], enfoques, 1)
        repo.guardar_guion(
            run_id, id_hoy, 1, "gancho", [{"titulo": "b", "texto": "t"}], "tp", {}, False
        )
        repo.guardar_guion(run_id, id_hoy, 2, "gancho2", [], "tp2", {"notas": {}}, True)
    with conexion() as con:
        elegidos = con.execute(
            "select titulo from angulos where run_id = ? and elegido", (run_id,)
        ).fetchall()
        estados = con.execute(
            "select estado, count(*) from enfoques where run_id = ? group by estado order by 1",
            (run_id,),
        ).fetchall()
        guiones = con.execute(
            "select version, aprobado_qc from guiones where run_id = ? order by version",
            (run_id,),
        ).fetchall()
    assert [tuple(e) for e in elegidos] == [("Ángulo de prueba",)]
    assert [tuple(e) for e in estados] == [("banco", 2), ("hoy", 1)]
    assert [tuple(g) for g in guiones] == [(1, False), (2, True)]
    assert {"Ángulo de prueba", "Otro"} <= set(repo.titulos_recientes())
