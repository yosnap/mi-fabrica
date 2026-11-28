from datetime import UTC, date, datetime
from decimal import Decimal

from fastapi.testclient import TestClient

from fabrica.panel import portada
from fabrica.panel.app import crear_app
from fabrica.panel.portada import Portada
from fabrica.settings import Settings

VACIA = Portada(fuentes={b: lambda p, a, t: None for b in ("pendiente", "salud", "gasto", "radar")})
INICIO = datetime(2026, 11, 26, 9, 0, tzinfo=UTC)


def cliente() -> TestClient:
    app = crear_app(ajustes=lambda: Settings(), estado=lambda a, p: {"version": "x"}, portada=VACIA)
    return TestClient(app, base_url="http://127.0.0.1:8742")


def test_por_aprobar_lista_corridas_e_ideas_del_perfil(monkeypatch):
    vistos = []

    def pendiente(perfil, a, ahora, maximo):
        vistos.append((perfil, maximo))
        return {
            "corridas": [
                {
                    "id": "run-9",
                    "estado": "esperando_aprobacion",
                    "inicio": INICIO,
                    "reel": False,
                    "activo": True,
                }
            ],
            "ideas": [{"id": 1, "titulo": "Idea <b>uno</b>", "puntuacion": 7}],
            "total_ideas": 1,
        }

    monkeypatch.setattr(portada, "_pendiente", pendiente)
    r = cliente().get("/p/prueba/por-aprobar")
    assert r.status_code == 200 and vistos == [("prueba", 50)]
    assert "/p/prueba/corridas/run-9" in r.text and "sin reel" in r.text
    assert "Idea &lt;b&gt;uno&lt;/b&gt;" in r.text and "Idea <b>" not in r.text
    assert 'aria-current="page"' in r.text and "Ver todo lo pendiente" not in r.text


def test_por_aprobar_sin_nada_lo_dice(monkeypatch):
    monkeypatch.setattr(
        portada, "_pendiente", lambda *a: {"corridas": [], "ideas": [], "total_ideas": 0}
    )
    assert "No hay nada esperando tu decisión." in cliente().get("/p/prueba/por-aprobar").text


def test_por_aprobar_con_la_base_caida_avisa_sin_500(monkeypatch):
    def roto(*_):
        raise RuntimeError("sin base")

    monkeypatch.setattr(portada, "_pendiente", roto)
    r = cliente().get("/p/prueba/por-aprobar")
    assert r.status_code == 200 and "No disponible" in r.text and "sin base" not in r.text


def test_el_radar_muestra_las_piezas_puntuadas_y_el_coste(monkeypatch):
    monkeypatch.setattr(
        portada,
        "_radar",
        lambda *a: {
            "semana": date(2026, 11, 23),
            "piezas": [
                {
                    "id": 1,
                    "competidor": "@cuenta",
                    "titulo": "Pieza <i>x</i>",
                    "url": "https://x.test/1",
                    "puntuacion": 9,
                    "categoria": "c",
                    "motivo": "Encaja con tu público",
                }
            ],
            "coste": Decimal("0.5"),
            "vacio": False,
        },
    )
    r = cliente().get("/p/prueba/radar")
    assert r.status_code == 200 and "23/11/2026" in r.text and "0,50 USD" in r.text
    assert "Pieza &lt;i&gt;x&lt;/i&gt;" in r.text and "9/10" in r.text
    assert 'rel="noreferrer noopener"' in r.text


def test_el_radar_vacio_y_el_roto_se_distinguen(monkeypatch):
    monkeypatch.setattr(
        portada,
        "_radar",
        lambda *a: {"semana": date(2026, 11, 23), "piezas": [], "coste": Decimal(0), "vacio": True},
    )
    assert "aún no ha puntuado" in cliente().get("/p/prueba/radar").text

    def roto(*_):
        raise RuntimeError("x")

    monkeypatch.setattr(portada, "_radar", roto)
    assert "No disponible" in cliente().get("/p/prueba/radar").text


def test_las_paginas_nuevas_no_existen_para_un_perfil_inventado():
    assert cliente().get("/p/inventado/por-aprobar").status_code == 404
    assert cliente().get("/p/inventado/radar").status_code == 404
