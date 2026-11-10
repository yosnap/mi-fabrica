from fastapi.testclient import TestClient

from fabrica.panel.app import _anfitrion, crear_app
from fabrica.panel.datos import resumen_estado
from fabrica.settings import Settings

DATOS = {
    "version": "9.9.9",
    "configuracion": [("Base de datos", True), ("Clave de YouTube", False)],
    "corridas": [
        {
            "id": "fabrica-<script>alert(1)</script>",
            "estado": "completada",
            "inicio": "2026-11-10 01:00",
            "coste": "0,10 US$",
        }
    ],
    "coste_hoy": "1,50 US$",
    "competencia": {"aprobado": 24, "propuesto": 0, "descartado": 12, "piezas": 116},
    "senales": {"aprendizaje": 1, "necesidad": 2, "queja": 3, "tendencia": 4},
    "nocturna_activa": False,
    "modo_publicacion": "borrador",
}


def cliente(datos=DATOS) -> TestClient:
    return TestClient(
        crear_app(ajustes=lambda: Settings(), estado=lambda a: datos),
        base_url="http://127.0.0.1:8742",
    )


def test_la_pagina_de_inicio_muestra_el_estado():
    r = cliente().get("/")
    assert r.status_code == 200
    assert "En pausa" in r.text and "24 vigilados" in r.text and "1,50 US$" in r.text
    assert 'lang="es"' in r.text and "Saltar al contenido" in r.text


def test_el_texto_sale_escapado():
    html = cliente().get("/").text
    assert "<script>alert(1)" not in html
    assert "&lt;script&gt;" in html


def test_solo_responde_a_localhost():
    c = TestClient(
        crear_app(ajustes=lambda: Settings(), estado=lambda a: DATOS),
        base_url="http://127.0.0.1:8742",
    )
    assert c.get("/", headers={"host": "malvado.example"}).status_code == 403
    assert c.get("/", headers={"host": "localhost:8742"}).status_code == 200
    assert c.get("/", headers={"host": "[::1]:8742"}).status_code == 200
    assert c.get("/", headers={"host": "127.0.0.1.malvado.example"}).status_code == 403


def test_anfitrion_quita_el_puerto():
    assert _anfitrion("localhost:8742") == "localhost"
    assert _anfitrion("[::1]:8742") == "[::1]"
    assert _anfitrion("") == ""


def test_cabeceras_de_seguridad_y_sin_documentacion_automatica():
    c = cliente()
    r = c.get("/")
    assert "default-src 'self'" in r.headers["content-security-policy"]
    assert r.headers["cache-control"] == "no-store"
    assert c.get("/docs").status_code == 404
    assert c.get("/openapi.json").status_code == 404


def test_estaticos_y_salud():
    c = cliente()
    assert c.get("/estaticos/panel.css").status_code == 200
    assert c.get("/estaticos/logo-codeia.png").status_code == 200
    assert c.get("/salud").text == "ok"


def test_un_bloque_roto_no_deja_la_pagina_en_blanco():
    datos = {
        **DATOS,
        "corridas": None,
        "competencia": None,
        "senales": None,
        "coste_hoy": None,
        "configuracion": None,
    }
    r = cliente(datos).get("/")
    assert r.status_code == 200
    assert "No se han podido leer las corridas" in r.text


def test_resumen_sin_base_de_datos_no_falla():
    r = resumen_estado(Settings(database_url=""))
    assert r["corridas"] is None and r["competencia"] is None
    assert r["nocturna_activa"] is False
    assert ("Base de datos", False) in r["configuracion"]


def test_la_configuracion_nunca_incluye_valores():
    r = resumen_estado(
        Settings(database_url="postgresql://u:secreto@h/db", youtube_api_key="CLAVE-SECRETA")
    )
    assert "secreto" not in str(r) and "CLAVE-SECRETA" not in str(r)
