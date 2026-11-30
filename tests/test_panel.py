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


HOY = datetime(2026, 11, 26, 9, 0, tzinfo=UTC)
PORTADA_LLENA = Portada(
    fuentes={
        "pendiente": lambda p, a, t: {
            "corridas": [
                {
                    "id": "run-1",
                    "estado": "esperando_aprobacion",
                    "inicio": HOY,
                    "reel": True,
                    "activo": False,
                }
            ],
            "ideas": [{"id": 3, "titulo": "Idea <script>alert(1)</script>", "puntuacion": 8}],
            "total_ideas": 4,
        },
        "salud": lambda p, a, t: {
            "servicio": True,
            "bot": {"estado": "escuchando", "texto": "Escuchando", "segundos": 12},
            "ultima": {"id": "run-1", "estado": "completada", "inicio": HOY},
            "proximas": [{"nombre": "Entrega nocturna", "cuando": HOY}],
        },
        "gasto": lambda p, a, t: {
            "hoy": {"guion": Decimal("1.25")},
            "semana": {"guion": Decimal("3.5")},
            "total_hoy": Decimal("1.25"),
            "total_semana": Decimal("3.5"),
            "tope_hoy": Decimal(5),
            "tope_semana": Decimal(15),
            "pct_hoy": 25,
            "pct_semana": 23,
            "dias": 3,
        },
        "radar": lambda p, a, t: {
            "semana": HOY.date(),
            "piezas": [
                {
                    "id": 1,
                    "competidor": "@cuenta",
                    "titulo": "Pieza",
                    "url": "https://x.test/1",
                    "puntuacion": 9,
                    "categoria": "c",
                    "motivo": "Encaja",
                }
            ],
            "coste": Decimal("0.004"),
            "vacio": False,
        },
    }
)


def test_la_pagina_de_inicio_muestra_los_cuatro_bloques_en_orden():
    c = TestClient(
        crear_app(ajustes=lambda: Settings(), estado=lambda a, p: DATOS, portada=PORTADA_LLENA),
        base_url="http://127.0.0.1:8742",
    )
    r = c.get("/p/prueba/")
    assert r.status_code == 200
    t = r.text
    orden = [
        t.index(x) for x in ('id="t-pendiente"', 'id="t-gasto"', 'id="t-salud"', 'id="t-radar"')
    ]
    assert orden == sorted(orden)
    assert "Esperando aprobación" in t and "Flujo parado" in t and "con reel" in t
    assert "En pausa" in t and "Escuchando" in t and "26/11/2026 09:00" in t
    assert "1,25 USD" in t and "25 % del tope de 5,00 USD" in t and 'value="25"' in t
    assert "menos de 0,01 USD" in t and "9/10" in t
    assert 'lang="es"' in t and "Saltar al contenido" in t
    assert "<script>alert(1)" not in t and "&lt;script&gt;" in t


def test_un_bloque_roto_dice_no_disponible_y_no_deja_la_pagina_en_blanco():
    r = cliente().get("/p/prueba/")
    assert r.status_code == 200
    assert r.text.count("No disponible") == 4 and "Por aprobar" in r.text


def test_la_navegacion_tiene_cinco_entradas_y_marca_la_actual():
    t = cliente().get("/p/prueba/").text
    for destino in (
        "/p/prueba/",
        "/p/prueba/por-aprobar",
        "/p/prueba/entregas",
        "/p/prueba/radar",
        "/p/prueba/ajustes",
    ):
        assert f'href="{destino}"' in t
    assert t.count('aria-current="page"') == 1
    mercado = cliente().get("/p/prueba/competidores").text
    assert 'aria-label="Mercado"' in mercado and "Radar" in mercado and "Señales" in mercado


def test_el_conmutador_de_tema_pone_la_cookie_y_vuelve_a_la_pagina():
    c = cliente()
    r = c.get("/tema?valor=oscuro&volver=/p/prueba/ideas", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/p/prueba/ideas"
    assert "tema=oscuro" in r.headers["set-cookie"]
    assert 'data-tema="oscuro"' in c.get("/p/prueba/").text
    fuera = c.get("/tema?valor=claro&volver=https://malvado.example", follow_redirects=False)
    assert fuera.headers["location"] == "/"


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


def test_resumen_sin_base_de_datos_no_falla(tmp_path):
    r = resumen_estado(Settings(sqlite_ruta=tmp_path / "no-existe.sqlite"), "prueba")
    assert r["corridas"] is None and r["competencia"] is None
    assert r["nocturna_activa"] is False
    assert ("Base de datos", False) in r["configuracion"]


def _base_vacia(tmp_path):
    import sqlite3

    ruta = tmp_path / "fabrica.sqlite"
    sqlite3.connect(ruta).close()
    return ruta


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


def test_la_configuracion_nunca_incluye_valores(monkeypatch, tmp_path):
    _sin_base(monkeypatch)
    r = resumen_estado(
        Settings(sqlite_ruta=_base_vacia(tmp_path), youtube_api_key="CLAVE-SECRETA"), "prueba"
    )
    assert "secreto" not in str(r) and "CLAVE-SECRETA" not in str(r)


def test_si_la_base_falla_no_se_reintenta_en_cada_bloque(monkeypatch, tmp_path):
    llamadas: list[str] = []
    _sin_base(monkeypatch, llamadas, falla=True)
    r = resumen_estado(Settings(sqlite_ruta=_base_vacia(tmp_path)), "prueba")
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
