from datetime import UTC, datetime
from decimal import Decimal

from fastapi.testclient import TestClient

from fabrica.panel.app import _anfitrion, crear_app
from fabrica.panel.datos import resumen_estado
from fabrica.panel.portada import Portada
from fabrica.settings import Settings

SIN_PORTADA = Portada(
    fuentes={b: lambda p, a, t: None for b in ("pendiente", "salud", "gasto", "radar")}
)

DATOS = {
    "version": "9.9.9",
    "configuracion": [("Base de datos", True), ("Clave de YouTube", False)],
    "corridas": [
        {
            "id": "fabrica-<script>alert(1)</script>",
            "estado": "completada",
            "inicio": datetime(2026, 11, 10, 1, 0, tzinfo=UTC),
            "coste": Decimal("0.1"),
        }
    ],
    "competencia": {"aprobado": 24, "propuesto": 0, "descartado": 12, "piezas": 116},
    "senales": {"aprendizaje": 1, "necesidad": 2, "queja": 3, "tendencia": 4},
    "nocturna_activa": False,
    "modo_publicacion": "borrador",
}


def cliente(datos=DATOS) -> TestClient:
    return TestClient(
        crear_app(ajustes=lambda: Settings(), estado=lambda a, p: datos, portada=SIN_PORTADA),
        base_url="http://127.0.0.1:8742",
    )


def test_la_pagina_de_inicio_muestra_el_estado():
    r = cliente().get("/p/prueba/")
    assert r.status_code == 200
    assert "En pausa" in r.text and "24 vigilados" in r.text and "0,10 USD" in r.text
    assert 'lang="es"' in r.text and "Saltar al contenido" in r.text


def test_el_texto_sale_escapado():
    html = cliente().get("/p/prueba/").text
    assert "<script>alert(1)" not in html
    assert "&lt;script&gt;" in html


def test_solo_responde_a_localhost():
    c = TestClient(
        crear_app(ajustes=lambda: Settings(), estado=lambda a, p: DATOS, portada=SIN_PORTADA),
        base_url="http://127.0.0.1:8742",
    )
    assert c.get("/p/prueba/", headers={"host": "malvado.example"}).status_code == 403
    assert c.get("/p/prueba/", headers={"host": "localhost:8742"}).status_code == 200
    assert c.get("/p/prueba/", headers={"host": "[::1]:8742"}).status_code == 200
    assert c.get("/p/prueba/", headers={"host": "127.0.0.1.malvado.example"}).status_code == 403


def test_anfitrion_quita_el_puerto():
    assert _anfitrion("localhost:8742") == "localhost"
    assert _anfitrion("[::1]:8742") == "[::1]"
    assert _anfitrion("") == ""


def test_cabeceras_de_seguridad_y_sin_documentacion_automatica():
    c = cliente()
    r = c.get("/p/prueba/")
    assert "default-src 'self'" in r.headers["content-security-policy"]
    assert r.headers["cache-control"] == "no-store"
    assert c.get("/docs").status_code == 404
    assert c.get("/openapi.json").status_code == 404


def test_estaticos_y_salud():
    c = cliente()
    assert c.get("/estaticos/panel.css").status_code == 200
    assert c.get("/estaticos/logo-codeia.png").status_code == 404
    assert c.get("/salud").text == "ok"


def test_un_bloque_roto_no_deja_la_pagina_en_blanco():
    datos = {
        **DATOS,
        "corridas": None,
        "competencia": None,
        "senales": None,
        "configuracion": None,
    }
    r = cliente(datos).get("/p/prueba/")
    assert r.status_code == 200
    assert "No se han podido leer las corridas" in r.text


def test_resumen_sin_base_de_datos_no_falla():
    r = resumen_estado(Settings(database_url=""), "prueba")
    assert r["corridas"] is None and r["competencia"] is None
    assert r["nocturna_activa"] is False
    assert ("Base de datos", False) in r["configuracion"]


def _sin_base(monkeypatch, llamadas: list[str] | None = None, falla: bool = False):
    """Sustituye los bloques que leen la base de datos: los tests nunca la tocan."""
    from fabrica.panel import datos

    def hacer(nombre, valor):
        def f(*_):
            if llamadas is not None:
                llamadas.append(nombre)
            if falla:
                raise RuntimeError("base caída")
            return valor

        return f

    monkeypatch.setattr(datos, "corridas", hacer("corridas", []))
    monkeypatch.setattr(datos, "competencia", hacer("competencia", {}))
    monkeypatch.setattr(datos, "senales", hacer("senales", {}))


def test_la_configuracion_nunca_incluye_valores(monkeypatch):
    _sin_base(monkeypatch)
    r = resumen_estado(
        Settings(database_url="postgresql://u:x@h/db", youtube_api_key="CLAVE-SECRETA"), "prueba"
    )
    assert "secreto" not in str(r) and "CLAVE-SECRETA" not in str(r)


def test_si_la_base_falla_no_se_reintenta_en_cada_bloque(monkeypatch):
    llamadas: list[str] = []
    _sin_base(monkeypatch, llamadas, falla=True)
    r = resumen_estado(Settings(database_url="postgresql://u:p@h/db"), "prueba")
    assert llamadas == ["corridas"]
    assert r["corridas"] is None and r["senales"] is None


def test_una_peticion_de_otro_origen_no_puede_cambiar_nada():
    from fastapi import Request

    app = crear_app(ajustes=lambda: Settings(), estado=lambda a, p: DATOS, portada=SIN_PORTADA)

    @app.post("/accion")
    def accion(request: Request):
        return {"hecho": True}

    c = TestClient(app, base_url="http://127.0.0.1:8742")
    assert c.post("/accion", headers={"sec-fetch-site": "cross-site"}).status_code == 403
    assert c.post("/accion", headers={"origin": "https://malvado.example"}).status_code == 403
    assert c.post("/accion", headers={"origin": "null"}).status_code == 403
    assert c.post("/accion", headers={"origin": "http://localhost:3000"}).status_code == 403
    assert c.post("/accion", headers={"origin": "http://127.0.0.1:9999"}).status_code == 403
    assert c.post("/accion", headers={"origin": "http://127.0.0.1:8742"}).status_code == 200
    assert c.post("/accion", headers={"sec-fetch-site": "same-origin"}).status_code == 200


def test_el_403_tambien_lleva_las_cabeceras_de_seguridad():
    r = cliente().get("/p/prueba/", headers={"host": "malvado.example"})
    assert r.status_code == 403
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["cross-origin-resource-policy"] == "same-origin"


def test_anfitrion_estricto():
    assert _anfitrion("[::1]evil.com") == ""
    assert _anfitrion("127.0.0.1:8742") == "127.0.0.1"
    assert _anfitrion("a b") == ""


def test_con_el_puerto_ocupado_no_arranca_ni_tumba(monkeypatch):
    import socket

    from fabrica.panel.servidor import arrancar_en_hilo

    with socket.socket() as ocupado:
        ocupado.bind(("127.0.0.1", 0))
        ocupado.listen()
        puerto = ocupado.getsockname()[1]
        assert arrancar_en_hilo(Settings(puerto_panel=puerto)) is None


def test_si_no_se_puede_construir_la_app_no_arranca_ni_tumba(monkeypatch):
    from fabrica.panel import servidor

    def rota():
        raise RuntimeError("faltan los estáticos")

    monkeypatch.setattr(servidor, "crear_app", rota)
    monkeypatch.setattr(servidor, "_puerto_libre", lambda puerto: True)
    assert servidor.arrancar_en_hilo(Settings()) is None


def test_desactivado_no_arranca():
    from fabrica.panel.servidor import arrancar_en_hilo

    assert arrancar_en_hilo(Settings(panel_activo=False)) is None


def test_el_puerto_se_valida():
    import pytest
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        Settings(puerto_panel=80)


def test_un_puerto_con_conexiones_cerradas_del_proceso_anterior_cuenta_como_libre():
    import socket

    from fabrica.panel.servidor import _puerto_libre

    escucha = socket.socket()
    escucha.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    escucha.bind(("127.0.0.1", 0))
    escucha.listen()
    puerto = escucha.getsockname()[1]
    cliente = socket.create_connection(("127.0.0.1", puerto))
    aceptada, _ = escucha.accept()
    aceptada.close()  # quien cierra primero queda en TIME_WAIT, como el servicio al reiniciarse
    cliente.close()
    escucha.close()
    assert _puerto_libre(puerto)


def test_la_politica_de_referrer_permite_que_los_formularios_lleven_su_origen():
    # Con «no-referrer» el navegador manda `Origin: null` en los formularios y el filtro los rechazaría.
    assert cliente().get("/p/prueba/").headers["referrer-policy"] == "same-origin"
