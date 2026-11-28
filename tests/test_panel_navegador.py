"""El panel visto por un navegador de verdad: los formularios envían cabeceras que el cliente de pruebas no imita."""

import socket
import threading
import time

import pytest
import uvicorn

from fabrica.panel.acceso import Acceso, guardar_clave
from fabrica.panel.app import crear_app
from fabrica.panel.competidores import Operaciones
from fabrica.produccion.carrusel_png import navegador_instalado
from fabrica.settings import Settings

pytestmark = pytest.mark.skipif(not navegador_instalado(), reason="Chromium no instalado")

CLAVE = "clave-de-prueba-123"
FILAS = [
    {
        "id": 7,
        "plataforma": "x",
        "nombre": "@prueba",
        "url": "https://x.com/prueba",
        "estado": "propuesto",
        "motivo": "m",
        "piezas": 0,
        "media": None,
        "ultima": None,
    },
]


@pytest.fixture
def servidor(tmp_path):
    from fabrica.panel import acceso

    fichero = tmp_path / "acceso.json"
    guardar_clave(CLAVE, fichero)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        puerto = s.getsockname()[1]
    decididos = []
    ops = Operaciones(
        detalle=lambda pf: FILAS,
        decidir=lambda pf, i, e: decididos.append((i, e)) or True,
        flojas=lambda f: {},
    )
    app = crear_app(
        ajustes=lambda: Settings(),
        estado=lambda a, p: {"version": "x"},
        competidores=ops,
        acceso=Acceso(exigido=True, fichero=fichero),
    )
    srv = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=puerto, log_level="warning"))
    threading.Thread(target=srv.run, daemon=True).start()
    for _ in range(100):
        if srv.started:
            break
        time.sleep(0.05)
    yield f"http://127.0.0.1:{puerto}", decididos
    srv.should_exit = True
    assert acceso  # el módulo queda importado para que conftest lo aísle


def test_entrar_aprobar_y_salir_con_un_navegador_real(servidor):
    from playwright.sync_api import sync_playwright

    base, decididos = servidor
    with sync_playwright() as p:
        navegador = p.chromium.launch()
        pagina = navegador.new_page()
        pagina.goto(base + "/p/prueba/competidores")
        assert pagina.url.endswith("/entrar")  # sin sesión no se ve nada

        pagina.fill("#clave", "contraseña-equivocada")
        pagina.click("button[type=submit]")
        assert pagina.url.endswith("/entrar") and "Contraseña incorrecta" in pagina.content()

        pagina.fill("#clave", CLAVE)
        pagina.click("button[type=submit]")
        assert (
            pagina.url == base + "/"
        )  # el formulario de entrada llega al servidor desde el navegador

        pagina.goto(base + "/p/prueba/competidores")
        pagina.click("button:has-text('Aprobar')")
        assert decididos == [(7, "aprobado")]  # el POST del botón también pasa el filtro de origen
        assert pagina.url.startswith(base + "/p/prueba/competidores?aviso=hecho")

        pagina.click("button:has-text('Salir')")
        assert pagina.url.endswith("/entrar")
        pagina.goto(base + "/p/prueba/competidores")
        assert pagina.url.endswith("/entrar")
        navegador.close()
