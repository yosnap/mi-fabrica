"""Las consultas que protegen de duplicados, contra la base de datos real (limpian lo suyo)."""

import uuid
from datetime import date

import pytest

from fabrica.estado import repositorio as repo
from fabrica.settings import cargar

pytestmark = pytest.mark.skipif(not cargar().database_url, reason="sin DATABASE_URL")


@pytest.fixture
def run_id():
    rid = f"prueba-{uuid.uuid4().hex[:8]}"
    repo.crear_run(rid, date.today())
    yield rid
    with repo.conexion() as con:
        con.execute("delete from fabrica.runs where run_id = %s", (rid,))


def test_registrar_la_aprobacion_dos_veces_deja_una_sola_fila(run_id):
    repo.registrar_aprobacion(run_id, "aprobado", "telegram", "Paulo")
    repo.registrar_aprobacion(run_id, "aprobado", "telegram", "Paulo")
    with repo.conexion() as con:
        n = con.execute(
            "select count(*) from fabrica.aprobaciones where run_id = %s", (run_id,)
        ).fetchone()[0]
    assert n == 1


def test_una_publicacion_en_vuelo_no_es_pendiente_y_al_rechazar_se_cancelan_las_demas(run_id):
    for red in ("instagram", "x"):
        repo.guardar_texto_publicacion(run_id, red, "carrusel", f"texto {red}")
    repo.marcar_publicacion(run_id, "x", "carrusel", "incierta", error="incierto: timeout")
    assert set(repo.publicaciones_pendientes(run_id, "carrusel")) == {"instagram"}
    assert repo.publicaciones_en_vuelo(run_id, "carrusel") == {"x": "incierto: timeout"}
    repo.cancelar_publicaciones(run_id)
    assert repo.publicaciones_pendientes(run_id, "carrusel") == {}
    with repo.conexion() as con:
        estados = dict(
            con.execute(
                "select red, estado from fabrica.publicaciones where run_id = %s", (run_id,)
            ).fetchall()
        )
    assert estados == {"instagram": "cancelada", "x": "incierta"}  # lo que ya salió no se toca


def test_borrar_artefactos_quita_solo_los_tipos_pedidos(run_id):
    repo.registrar_artefacto(run_id, "carrusel", "r/slide-08.png", "h", 1)
    repo.registrar_artefacto(run_id, "guia_pdf_1", "r/guia.pdf", "h", 1)
    repo.borrar_artefactos(run_id, ["carrusel"])
    assert repo.artefactos_de(run_id, "carrusel") == []
    assert len(repo.artefactos_de(run_id, "guia_pdf_1")) == 1
