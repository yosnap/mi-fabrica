from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from fabrica.panel import consultas
from fabrica.panel.app import crear_app
from fabrica.panel.mercado import OperacionesMercado
from fabrica.settings import Settings

AHORA = datetime(2026, 11, 10, 1, 0, tzinfo=UTC)


def idea(id=1, estado="propuesta", **extra):
    base = {
        "id": id,
        "titulo": "Idea <b>uno</b>",
        "gancho": "Gancho <script>alert(1)</script>",
        "por_que": "Porque sí",
        "encaje": "Encaja",
        "oferta": "Oferta X",
        "puntuacion": 8,
        "estado": estado,
        "run_id": None,
        "creada": AHORA,
        "piezas": [{"titulo": "Pieza <i>", "url": "https://yt/1", "competidor": "Canal"}],
        "senales": [{"texto": "Señal <u>", "url": "https://web/1", "tipo": "necesidad"}],
    }
    return {**base, **extra}


class Falsa:
    def __init__(self):
        self.llamadas: list[tuple] = []
        self.ideas = {
            1: idea(1, "propuesta"),
            2: idea(2, "guardada"),
            3: idea(3, "producida", run_id="fabrica-2026-11-09-1"),
        }

    def op(self, **cambios) -> OperacionesMercado:
        def decidir(i, e):
            self.llamadas.append(("decidir", i, e))
            return True

        def retirar(i):
            self.llamadas.append(("retirar", i))
            return True

        base = {
            "ideas": lambda e, n: (
                [v for v in self.ideas.values() if e in (None, v["estado"])],
                3,
                {"propuesta": 1, "guardada": 1, "producida": 1},
            ),
            "idea": lambda i: (
                {k: self.ideas[i][k] for k in ("id", "titulo", "estado")}
                if i in self.ideas
                else None
            ),
            "senales": lambda t, n: (
                [
                    {
                        "id": 1,
                        "fuente": "youtube",
                        "url": "https://yt/c",
                        "origen": "v",
                        "texto": "Necesito <b>ayuda</b>",
                        "tipo": "necesidad",
                        "tema": "n8n",
                        "publicado": AHORA,
                        "capturada": AHORA,
                    }
                ],
                60,
                {"necesidad": 7, "ruido": 322},
            ),
            "decidir": decidir,
            "retirar": retirar,
        }
        base.update(cambios)
        return OperacionesMercado(**base)


def cliente(op) -> TestClient:
    app = crear_app(
        ajustes=lambda: Settings(), estado=lambda a: {"version": "x"}, operaciones_mercado=op
    )
    return TestClient(app, base_url="http://127.0.0.1:8742", follow_redirects=False)


def test_la_lista_de_ideas_muestra_fuentes_y_escapa_todo():
    r = cliente(Falsa().op()).get("/ideas")
    assert r.status_code == 200
    assert "<script>alert(1)" not in r.text and "&lt;script&gt;" in r.text
    assert (
        "Idea &lt;b&gt;uno&lt;/b&gt;" in r.text
        and "Pieza &lt;i&gt;" in r.text
        and "Señal &lt;u&gt;" in r.text
    )
    assert "Fuentes (1 piezas, 1 señales)" in r.text
    assert 'rel="noreferrer noopener"' in r.text
    assert "/corridas/fabrica-2026-11-09-1" in r.text  # la idea producida enlaza a su corrida


def test_cada_estado_ofrece_sus_acciones():
    html = cliente(Falsa().op()).get("/ideas").text
    assert "/ideas/1/guardar" in html and "/ideas/1/confirmar/descartar" in html  # propuesta
    assert "/ideas/2/confirmar/retirar" in html and "/ideas/2/guardar" not in html  # guardada
    assert "/ideas/3/" not in html  # producida: solo lectura


def test_guardar_descartar_y_retirar_usan_el_repositorio():
    f = Falsa()
    c = cliente(f.op())
    assert c.post("/ideas/1/guardar").headers["location"] == "/ideas?aviso=hecho"
    assert c.post("/ideas/1/descartar").headers["location"].endswith("hecho")
    assert c.post("/ideas/2/retirar").headers["location"].endswith("hecho")
    assert f.llamadas == [("decidir", 1, "guardada"), ("decidir", 1, "descartada"), ("retirar", 2)]


def test_descartar_y_retirar_piden_confirmacion_que_no_cambia_nada():
    f = Falsa()
    c = cliente(f.op())
    assert "Idea &lt;b&gt;uno" in c.get("/ideas/1/confirmar/descartar").text
    assert c.get("/ideas/2/confirmar/retirar").status_code == 200
    assert f.llamadas == []
    assert c.get("/ideas/1/confirmar/guardar").status_code == 404
    # una acción que no corresponde al estado de la idea vuelve a la lista sin tocar nada
    assert c.get("/ideas/1/confirmar/retirar").headers["location"].endswith("nohecho")
    assert c.get("/ideas/99/confirmar/descartar").headers["location"].endswith("nohecho")


def test_acciones_desconocidas_o_ya_decididas_no_rompen():
    f = Falsa()
    c = cliente(f.op(decidir=lambda i, e: False))
    assert c.post("/ideas/1/borrar").headers["location"].endswith("nohecho")
    assert c.post("/ideas/1/guardar").headers["location"].endswith("nohecho")

    def rota(*_):
        raise RuntimeError("base caída")

    assert (
        cliente(f.op(decidir=rota)).post("/ideas/1/guardar").headers["location"].endswith("error")
    )


def test_un_aviso_desconocido_no_se_refleja():
    r = cliente(Falsa().op()).get("/ideas?aviso=<script>alert(1)</script>")
    assert "<script>alert" not in r.text and 'role="status"' not in r.text


def test_filtros_inventados_se_ignoran():
    vistos = []

    def ideas(e, n):
        vistos.append(("ideas", e, n))
        return [], 0, {}

    def senales(t, n):
        vistos.append(("senales", t, n))
        return [], 0, {}

    c = cliente(Falsa().op(ideas=ideas, senales=senales))
    c.get("/ideas?estado=' or 1=1--&pagina=abc")
    c.get("/senales?tipo=<x>&pagina=-3")
    assert vistos == [("ideas", None, 1), ("senales", None, 1)]


def test_senales_muestran_filtros_y_escapan():
    r = cliente(Falsa().op()).get("/senales")
    assert r.status_code == 200 and "Necesito &lt;b&gt;ayuda&lt;/b&gt;" in r.text
    assert "necesidad (7)" in r.text and "ruido (322)" in r.text and "Página 1 de 3" in r.text
    assert "n8n" in r.text


def test_si_la_base_falla_ideas_y_senales_avisan_sin_500():
    def roto(*_):
        raise RuntimeError("sin base")

    c = cliente(Falsa().op(ideas=roto, senales=roto))
    assert "No se han podido leer las ideas" in c.get("/ideas").text
    assert "No se han podido leer las señales" in c.get("/senales").text


def test_las_acciones_de_ideas_rechazan_envios_de_otras_webs():
    f = Falsa()
    c = cliente(f.op())
    for ruta in ("/ideas/1/guardar", "/ideas/1/descartar", "/ideas/2/retirar"):
        assert c.post(ruta, headers={"sec-fetch-site": "cross-site"}).status_code == 403
        assert c.post(ruta, headers={"origin": "https://malvado.example"}).status_code == 403
    assert f.llamadas == []


def test_cambiar_una_idea_vacia_la_cache():
    llamadas = []

    def ideas(e, n):
        llamadas.append(1)
        return [], 0, {}

    c = cliente(Falsa().op(ideas=ideas))
    c.get("/ideas")
    c.get("/ideas")
    assert len(llamadas) == 1
    c.post("/ideas/1/guardar")
    c.get("/ideas")
    assert len(llamadas) == 2


@pytest.mark.parametrize("tipo", ["necesidad", None])
def test_consulta_de_senales_filtra_por_tipo_y_oculta_el_ruido_por_defecto(monkeypatch, tipo):
    from contextlib import contextmanager

    sqls = []

    class Cursor:
        def __init__(self, filas):
            self.filas = filas

        def fetchall(self):
            return self.filas

        def fetchone(self):
            return self.filas[0]

    class Con:
        def execute(self, sql, par=()):
            sqls.append((sql, par))
            return Cursor([(0,)] if "count(*) from fabrica.senales where" in sql else [])

    @contextmanager
    def falsa():
        yield Con()

    monkeypatch.setattr(consultas, "conexion", falsa)
    consultas.senales(tipo, 1)
    primera = sqls[0]
    if tipo:
        assert "where tipo = %s" in primera[0] and primera[1][0] == tipo
    else:
        assert "tipo <> 'ruido'" in primera[0]


def test_tras_una_accion_se_vuelve_al_mismo_filtro_y_pagina():
    f = Falsa()
    c = cliente(f.op())
    form = {"content-type": "application/x-www-form-urlencoded"}
    r = c.post(
        "/ideas/1/guardar",
        content="volver=%2Fideas%3Festado%3Dpropuesta%26pagina%3D2",
        headers=form,
    )
    assert r.headers["location"] == "/ideas?estado=propuesta&pagina=2&aviso=hecho"
    # un aviso viejo del destino no se acumula
    r = c.post(
        "/ideas/1/guardar",
        content="volver=%2Fideas%3Festado%3Dpropuesta%26aviso%3Dnohecho",
        headers=form,
    )
    assert r.headers["location"] == "/ideas?estado=propuesta&aviso=hecho"


@pytest.mark.parametrize(
    "malo",
    [
        "https://malvado.example",
        "//malvado.example",
        "/corridas",
        "/ideas/../corridas",
        "javascript:alert(1)",
        "/ideas?a=<x>",
        "/ideasx",
        "",
    ],
)
def test_el_destino_de_vuelta_solo_puede_ser_la_lista_de_ideas(malo):
    from urllib.parse import quote

    c = cliente(Falsa().op())
    r = c.post(
        "/ideas/1/guardar",
        content=f"volver={quote(malo, safe='')}",
        headers={"content-type": "application/x-www-form-urlencoded"},
    )
    assert r.headers["location"] == "/ideas?aviso=hecho"


def test_los_formularios_y_la_confirmacion_conservan_el_filtro():
    c = cliente(Falsa().op())
    html = c.get("/ideas?estado=propuesta&pagina=2").text
    assert 'name="volver" value="/ideas?estado=propuesta&amp;pagina=2"' in html
    assert "confirmar/descartar?volver=/ideas%3Festado%3Dpropuesta%26pagina%3D2" in html
    conf = c.get(
        "/ideas/1/confirmar/descartar?volver=/ideas%3Festado%3Dpropuesta%26pagina%3D2"
    ).text
    assert (
        'value="/ideas?estado=propuesta&amp;pagina=2"' in conf
        and 'href="/ideas?estado=propuesta&amp;pagina=2"' in conf
    )
    # un volver malicioso en la confirmación se cambia por la lista
    conf = c.get("/ideas/1/confirmar/descartar?volver=https://malvado.example").text
    assert "malvado" not in conf


def test_la_vista_por_defecto_pone_primero_las_propuestas(monkeypatch):
    from contextlib import contextmanager

    sqls = []

    class Cursor:
        def __init__(self, filas):
            self.filas = filas

        def fetchall(self):
            return self.filas

        def fetchone(self):
            return self.filas[0]

    class Con:
        def execute(self, sql, par=()):
            sqls.append(sql)
            return Cursor([(0,)] if "count(*)" in sql and "group by" not in sql else [])

    @contextmanager
    def falsa():
        yield Con()

    monkeypatch.setattr(consultas, "conexion", falsa)
    consultas.ideas(None, 1)
    assert "order by (estado = 'propuesta') desc, puntuacion desc, id limit" in sqls[0]
