"""Flujo completo contra la base de datos real. Se salta si no hay DATABASE_URL.

Usa corridas con prefijo 'prueba-' y borra sus filas al terminar.
"""

import uuid
from datetime import date

import pytest
from dbos import DBOS, SetWorkflowID

from fabrica.estado.repositorio import conexion
from fabrica.orquestacion.eventos import TEMA_APROBACION, mensaje_aprobacion
from fabrica.settings import cargar

pytestmark = pytest.mark.skipif(not cargar().database_url, reason="sin DATABASE_URL")


@pytest.fixture(scope="module")
def dbos_activo():
    from fabrica.orquestacion.arranque import iniciar_dbos
    from fabrica.orquestacion.flujo import corre_la_fabrica  # noqa: F401  (registra el flujo)

    iniciar_dbos()
    yield
    DBOS.destroy()


@pytest.fixture
def run_id():
    rid = f"prueba-{uuid.uuid4().hex[:8]}"
    yield rid
    with conexion() as con:
        con.execute("delete from fabrica.runs where run_id = %s", (rid,))


def estado_y_decisiones(rid: str):
    with conexion() as con:
        estado = con.execute("select estado from fabrica.runs where run_id = %s", (rid,)).fetchone()
        decisiones = con.execute(
            "select decision, canal, decidido_por from fabrica.aprobaciones where run_id = %s",
            (rid,),
        ).fetchall()
    return estado[0], decisiones


def lanzar(rid: str):
    from fabrica.orquestacion.flujo import corre_la_fabrica

    with SetWorkflowID(rid):
        return DBOS.start_workflow(corre_la_fabrica, rid, date.today().isoformat())


def test_aprobacion_completa_el_run(dbos_activo, run_id):
    h = lanzar(run_id)
    DBOS.send(run_id, mensaje_aprobacion("aprobado", "Paulo", "telegram"), TEMA_APROBACION)
    assert h.get_result() == "aprobado"
    assert estado_y_decisiones(run_id) == ("completada", [("aprobado", "telegram", "Paulo")])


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
