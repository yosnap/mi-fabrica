"""El perfil va en la ruta: solo valen los que tienen ficha y cada uno ve solo lo suyo."""

import pytest
from fastapi.testclient import TestClient

from fabrica.panel import consultas
from fabrica.panel.app import crear_app
from fabrica.panel.competidores import Operaciones
from fabrica.panel.portada import Portada
from fabrica.perfiles import ficha
from fabrica.settings import Settings


def cliente(**kw) -> TestClient:
    vacia = Portada(
        fuentes={b: lambda p, a, t: None for b in ("pendiente", "salud", "gasto", "radar")}
    )
    app = crear_app(
        ajustes=lambda: Settings(), estado=lambda a, p: {"version": "x"}, portada=vacia, **kw
    )
    return TestClient(app, base_url="http://127.0.0.1:8742")


def segundo_perfil(monkeypatch, tmp_path, extra: str = "") -> None:
    raiz = ficha.base()
    d = raiz / "otro"
    d.mkdir()
    (d / "perfil.toml").write_text(
        'nombre = "Otro"\nhermes = "otro"\nnicho = "n"\nperfil = "p"\n' + extra, encoding="utf-8"
    )
    for nombre in ("hechos.md", "temas.md"):
        (d / nombre).write_text("- dato\n", encoding="utf-8")


def test_el_selector_lista_exactamente_los_perfiles_con_ficha(monkeypatch, tmp_path):
    segundo_perfil(monkeypatch, tmp_path)
    html = cliente().get("/").text
    assert "/p/prueba/" in html and "/p/otro/" in html
    assert set(ficha.perfiles_con_ficha()) == {"prueba", "otro"}


@pytest.mark.parametrize(
    "ruta", ["/p/inventado/", "/p/..%2Fprueba/", "/p/PRUEBA/", "/p/a b/corridas"]
)
def test_un_perfil_inventado_da_404(ruta):
    assert cliente().get(ruta).status_code == 404


def test_el_404_de_perfil_para_el_navegador_es_una_pagina():
    r = cliente().get("/p/inventado/", headers={"accept": "text/html"})
    assert r.status_code == 404 and "<html" in r.text and "No existe ese perfil" in r.text


def test_el_cambio_de_perfil_redirige_o_da_404(monkeypatch, tmp_path):
    segundo_perfil(monkeypatch, tmp_path)
    c = cliente()
    r = c.get("/perfil?perfil=otro", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/p/otro/"
    assert c.get("/perfil?perfil=nadie", follow_redirects=False).status_code == 404


def test_cada_pagina_filtra_las_consultas_por_su_perfil(monkeypatch):
    sqls = []

    class Cursor:
        def __init__(self, cuenta):
            self.cuenta = cuenta

        def fetchall(self):
            return [(0,)] if self.cuenta else []

        def fetchone(self):
            return (0,)

    class Con:
        def execute(self, sql, par=()):
            sqls.append((sql, par))
            return Cursor("count(*)" in sql and "group by" not in sql)

    from contextlib import contextmanager

    @contextmanager
    def falsa():
        yield Con()

    monkeypatch.setattr(consultas, "conexion", falsa)
    consultas.corridas("prueba", 1)
    consultas.publicaciones("prueba", None, 1)
    consultas.piezas("prueba", 1)
    consultas.ideas("prueba", None, 1)
    consultas.senales("prueba", None, 1)
    consultas.competidores("prueba")
    assert sqls
    for sql, par in sqls:
        assert "perfil" in sql and "prueba" in par, sql


def test_la_marca_del_perfil_sale_de_su_ficha(monkeypatch, tmp_path):
    segundo_perfil(monkeypatch, tmp_path, '[marca]\ncolor = "#1a6b3c"\nlogo = "logo.png"\n')
    (ficha.base() / "otro" / "logo.png").write_bytes(b"\x89PNG")
    c = cliente()
    css = c.get("/p/otro/marca.css")
    assert (
        css.status_code == 200 and "--acento: #1a6b3c" in css.text and "--sobre-acento" in css.text
    )
    assert c.get("/p/otro/logo").content == b"\x89PNG"
    assert c.get("/p/prueba/marca.css").text == ""  # sin marca: acento neutro del panel
    assert c.get("/p/prueba/logo").status_code == 404
    assert (
        "/p/otro/logo" in c.get("/p/otro/").text
        and "/p/prueba/logo" not in c.get("/p/prueba/").text
    )


def test_el_logo_sigue_enlaces_dentro_de_la_ficha_pero_no_sale_de_ella(monkeypatch, tmp_path):
    segundo_perfil(monkeypatch, tmp_path, '[marca]\ncolor = "#1a6b3c"\nlogo = "logo.png"\n')
    carpeta = ficha.base() / "otro"
    (carpeta / "real.png").write_bytes(b"\x89PNG")
    (carpeta / "logo.png").symlink_to(carpeta / "real.png")
    c = cliente()
    assert c.get("/p/otro/logo").content == b"\x89PNG"
    (carpeta / "logo.png").unlink()
    fuera = tmp_path / "fuera.png"
    fuera.write_bytes(b"\x89PNG")
    (carpeta / "logo.png").symlink_to(fuera)
    assert c.get("/p/otro/logo").status_code == 404


def test_el_logo_no_sale_de_la_carpeta_de_la_ficha():
    assert cliente().get("/p/prueba/logo").status_code == 404


def test_las_tareas_de_competidores_no_se_mezclan_entre_perfiles():
    op = Operaciones()
    assert op.tareas_de("a") is not op.tareas_de("b")


@pytest.mark.parametrize(
    "volver,esperado",
    [
        ("/p/prueba/ideas", "/p/prueba/ideas"),
        ("//malo.example", "/"),
        ("https://malo.example", "/"),
        ("/\\malo", "/"),
    ],
)
def test_el_tema_solo_vuelve_a_rutas_del_propio_panel(volver, esperado):
    r = cliente().get("/tema", params={"valor": "oscuro", "volver": volver}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == esperado
    assert "tema=oscuro" in r.headers["set-cookie"]


def test_el_tema_se_refleja_en_la_pagina():
    c = cliente()
    c.cookies.set("tema", "oscuro")
    assert 'data-tema="oscuro"' in c.get("/p/prueba/").text
