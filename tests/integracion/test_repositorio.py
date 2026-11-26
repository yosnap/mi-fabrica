"""Las consultas que protegen de duplicados, contra la base de datos real (limpian lo suyo)."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

from fabrica.estado import repositorio as repo
from fabrica.settings import cargar

pytestmark = pytest.mark.skipif(not cargar().database_url, reason="sin DATABASE_URL")


@pytest.fixture
def run_id():
    rid = f"fabrica-prueba-{date.today()}-{uuid.uuid4().hex[:8]}"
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


def test_el_consumo_se_guarda_y_se_suma_por_corrida_y_estacion(run_id):
    repo.guardar_consumo(run_id, "guion", "m", 1000, 2000, Decimal("0.5"))
    repo.guardar_consumo(run_id, "guion", "m", 10, 20, Decimal("0.25"))
    repo.guardar_consumo(run_id, "investigacion", "m", None, None, None)  # sin uso ni precio
    assert repo.coste_por_estacion(run_id) == {
        "guion": Decimal("0.75"),
        "investigacion": Decimal(0),
    }
    zona = "Europe/Madrid"
    hoy = datetime.now(ZoneInfo(zona)).date()
    assert repo.coste_del_dia(hoy, zona) >= Decimal("0.75")
    assert repo.coste_del_dia(date(2000, 1, 1), zona) == Decimal(0)


def test_borrar_la_corrida_borra_su_consumo(run_id):
    repo.guardar_consumo(run_id, "guion", "m", 1, 1, Decimal("0.1"))
    with repo.conexion() as con:
        con.execute("delete from fabrica.runs where run_id = %s", (run_id,))
    assert repo.coste_por_estacion(run_id) == {}


def test_retirar_solo_descarta_ideas_guardadas_y_nunca_una_en_produccion():
    from fabrica.ideas import repositorio as ideas

    creadas = [
        ideas.guardar(f"prueba-{uuid.uuid4().hex[:6]}", "g", "p", "e", "o", 5, [1, 2])
        for _ in range(3)
    ]
    try:
        propuesta, guardada, producida = creadas
        assert ideas.decidir(guardada, "guardada")
        assert ideas.decidir(producida, "guardada")
        with repo.conexion() as con:
            con.execute("update fabrica.ideas set estado = 'producida' where id = %s", (producida,))
        assert not ideas.retirar(propuesta)  # una propuesta no se retira: se decide
        assert not ideas.retirar(producida)  # una idea que ya se está produciendo, jamás
        assert ideas.retirar(guardada)
        assert not ideas.retirar(guardada)  # y no se repite
        with repo.conexion() as con:
            estados = dict(
                con.execute(
                    "select id, estado from fabrica.ideas where id = any(%s)", (creadas,)
                ).fetchall()
            )
        assert estados == {propuesta: "propuesta", guardada: "descartada", producida: "producida"}
    finally:
        with repo.conexion() as con:
            con.execute("delete from fabrica.ideas where id = any(%s)", (creadas,))


@pytest.fixture
def dos_perfiles():
    """Dos perfiles de prueba; limpia lo que dejen en piezas, ideas, competidores, señales y runs."""
    sufijo = uuid.uuid4().hex[:6]
    perfiles = (f"pa-{sufijo}", f"pb-{sufijo}")
    yield perfiles
    with repo.conexion() as con:
        for tabla in ("piezas_vigiladas", "ideas", "competidores", "senales", "runs"):
            con.execute(f"delete from fabrica.{tabla} where perfil = any(%s)", (list(perfiles),))


def test_un_competidor_y_una_senal_con_el_mismo_identificador_conviven_en_dos_perfiles(
    dos_perfiles, monkeypatch
):
    from fabrica.senales import repositorio as senales
    from fabrica.senales.modelos import Bruta, Senal
    from fabrica.vigilancia import repositorio as competencia
    from fabrica.vigilancia.modelos import Candidato

    candidato = Candidato("youtube", "UCmismo", "Canal", "https://x", "d", 10)
    senal = Senal(Bruta("youtube", "idmismo", "https://x", "texto"), "necesidad", "tema")
    for perfil in dos_perfiles:
        monkeypatch.setenv("FABRICA_PERFIL", perfil)
        assert competencia.proponer(candidato, "motivo") is not None
        assert senales.guardar([senal]) == 1
    for perfil in dos_perfiles:
        monkeypatch.setenv("FABRICA_PERFIL", perfil)
        assert competencia.conocidos("youtube") == {"UCmismo"}
        assert senales.conocidas("youtube", ["idmismo"]) == {"idmismo"}
        assert (
            competencia.proponer(candidato, "motivo") is None
        )  # dentro del perfil sigue sin duplicar


def test_una_fila_insertada_sin_perfil_queda_como_codeia():
    rid = f"fabrica-prueba-{date.today()}-{uuid.uuid4().hex[:8]}"
    with repo.conexion() as con:
        try:
            con.execute(
                "insert into fabrica.runs (run_id, fecha) values (%s, %s)", (rid, date.today())
            )
            perfil = con.execute(
                "select perfil from fabrica.runs where run_id = %s", (rid,)
            ).fetchone()[0]
        finally:
            con.execute("delete from fabrica.runs where run_id = %s", (rid,))
    assert perfil == "codeia"


def test_guardar_piezas_usa_la_clave_por_perfil(dos_perfiles, monkeypatch):
    from fabrica.vigilancia import repositorio as competencia
    from fabrica.vigilancia.modelos import Candidato, Pieza

    candidato = Candidato("youtube", "UCpiezas", "Canal", "https://x", "d", 10)
    pieza = Pieza("youtube", "videomismo", "https://x/v", "titulo", vistas=5)
    for perfil in dos_perfiles:
        monkeypatch.setenv("FABRICA_PERFIL", perfil)
        competidor_id = competencia.proponer(candidato, "motivo")
        assert competencia.guardar_piezas(competidor_id, [pieza]) == 1
        assert competencia.guardar_piezas(competidor_id, [pieza]) == 1  # repetir actualiza
    with repo.conexion() as con:
        filas = con.execute(
            "select perfil, count(*) from fabrica.piezas_vigiladas where perfil = any(%s)"
            " group by perfil",
            (list(dos_perfiles),),
        ).fetchall()
    assert dict(filas) == {perfil: 1 for perfil in dos_perfiles}


def test_las_lecturas_no_mezclan_perfiles(dos_perfiles, monkeypatch):
    from fabrica.ideas import repositorio as ideas
    from fabrica.vigilancia import repositorio as competencia
    from fabrica.vigilancia.modelos import Candidato

    pa, pb = dos_perfiles
    monkeypatch.setenv("FABRICA_PERFIL", pa)
    ideas.guardar("idea de a", "g", "p", "e", "o", 5, [1, 2])
    ideas_a = ideas.por_estado("propuesta")
    competidor_a = competencia.proponer(Candidato("youtube", "UCa", "A", "https://x", "d", 1), "m")
    monkeypatch.setenv("FABRICA_PERFIL", pb)
    assert not any(i.titulo == "idea de a" for i in ideas.por_estado("propuesta"))
    assert competidor_a not in {c.id for c in competencia.por_estado("propuesto")}
    assert ideas_a  # la idea de a sigue donde estaba
    # Una corrida de b solo reserva ideas de b, aunque a tenga una guardada.
    monkeypatch.setenv("FABRICA_PERFIL", pa)
    assert ideas.decidir(ideas_a[0].id, "guardada")
    run_b = f"fabrica-{pb}-2026-11-03"
    repo.crear_run(run_b, date(2026, 11, 3))
    assert ideas.tomar_para_produccion(run_b) is None
    run_a = f"fabrica-{pa}-2026-11-03"
    repo.crear_run(run_a, date(2026, 11, 3))
    assert ideas.tomar_para_produccion(run_a).titulo == "idea de a"


def test_las_escrituras_de_una_corrida_guardan_el_perfil_del_run_id(dos_perfiles, monkeypatch):
    pa, pb = dos_perfiles
    monkeypatch.setenv("FABRICA_PERFIL", pa)
    run_b = f"fabrica-{pb}-2026-11-03"
    repo.crear_run(run_b, date(2026, 11, 3))
    repo.guardar_texto_publicacion(run_b, "x", "carrusel", "t")
    repo.guardar_consumo(run_b, "guion", "m", 1, 1, Decimal("0.1"))
    with repo.conexion() as con:
        perfiles = {
            con.execute(f"select perfil from fabrica.{t} where run_id = %s", (run_b,)).fetchone()[0]
            for t in ("runs", "publicaciones", "consumo_llm")
        }
    assert perfiles == {pb}
