"""El coste detallado de la ficha: una fila por estación, con tokens nulos tratados como cero."""

from datetime import date
from decimal import Decimal

import pytest

from fabrica.estado import repositorio as repo
from fabrica.estado.repositorio import guardar_consumo as consumo  # el conftest lo anula
from fabrica.panel import consultas, datos, veredicto
from fabrica.settings import Settings

RUN = "fabrica-prueba-2026-11-26"
OTRA = "fabrica-prueba-2026-11-27"


@pytest.fixture
def runs():
    repo.crear_run(RUN, date(2026, 11, 26))
    repo.crear_run(OTRA, date(2026, 11, 27))


def costes(run=RUN):
    return consultas.corrida("prueba", run)["costes"]


def test_dos_estaciones_y_dos_modelos_con_cifras_exactas(runs):
    consumo(RUN, "guion", "modelo-a", 1000, 200, Decimal("0.30"))
    consumo(RUN, "guion", "modelo-a", 500, 100, Decimal("0.10"))
    consumo(RUN, "juez", "modelo-b", 40, 10, Decimal("0.05"))
    assert costes() == [
        {
            "estacion": "guion", "peticiones": 2, "modelos": ["modelo-a"],
            "tokens_entrada": 1500, "tokens_salida": 300, "coste": Decimal("0.4"),
            "tokens": "completo",
        },
        {
            "estacion": "juez", "peticiones": 1, "modelos": ["modelo-b"],
            "tokens_entrada": 40, "tokens_salida": 10, "coste": Decimal("0.05"),
            "tokens": "completo",
        },
    ]  # fmt: skip
    total = veredicto.coste({"costes": costes()})
    assert total == Decimal("0.45")
    with repo.lectura() as con:
        assert total == Decimal(
            str(
                con.execute(
                    "select sum(coste_usd) from consumo_llm where run_id = ?", (RUN,)
                ).fetchone()[0]
            )
        )


def test_una_estacion_con_varios_modelos_los_lista_y_suma_sus_peticiones(runs):
    consumo(RUN, "hechos", "zeta", 10, 1, Decimal("0.01"))
    consumo(RUN, "hechos", "alfa", 20, 2, Decimal("0.02"))
    consumo(RUN, "hechos", "alfa", 30, 3, Decimal("0.03"))
    (fila,) = costes()
    assert fila["peticiones"] == 3
    assert fila["modelos"] == ["alfa", "zeta"]
    assert (fila["tokens_entrada"], fila["tokens_salida"]) == (60, 6)
    assert fila["coste"] == Decimal("0.06")


def test_el_orden_es_por_coste_descendente_y_a_igualdad_por_estacion(runs):
    for estacion, coste in (("reel", "0.10"), ("carrusel", "0.10"), ("guion", "0.50")):
        consumo(RUN, estacion, "m", 1, 1, Decimal(coste))
    assert [c["estacion"] for c in costes()] == ["guion", "carrusel", "reel"]


def test_los_tokens_nulos_suman_cero_y_se_distinguen_de_un_cero(runs):
    consumo(RUN, "guion", "m", None, None, Decimal("0.2"))
    consumo(RUN, "juez", "m", 5, None, Decimal("0.1"))
    consumo(RUN, "reel", "m", 0, 0, Decimal("0.05"))
    por = {c["estacion"]: c for c in costes()}
    assert por["guion"]["tokens"] == "ninguno"
    assert por["guion"]["tokens_entrada"] == 0
    assert por["juez"]["tokens"] == "parcial"
    assert por["juez"]["tokens_entrada"] == 5
    assert por["reel"]["tokens"] == "completo"


def test_sin_consumo_no_hay_costes(runs):
    assert costes() == []


def test_no_se_mezclan_corridas(runs):
    consumo(RUN, "guion", "m", 1, 1, Decimal("0.1"))
    consumo(OTRA, "guion", "m", 100, 100, Decimal(9))
    (fila,) = costes()
    assert (fila["peticiones"], fila["tokens_entrada"], fila["coste"]) == (1, 1, Decimal("0.1"))


def test_el_total_de_la_ficha_coincide_con_el_de_la_portada(runs):
    consumo(RUN, "guion", "m", 1, 1, Decimal("0.1234"))
    consumo(RUN, "guion", "n", 1, 1, Decimal("0.0001"))
    consumo(RUN, "juez", "m", None, None, Decimal("0.0003"))
    ficha = veredicto.coste({"costes": costes()})
    (portada,) = [c for c in datos.corridas(Settings(), "prueba") if c["id"] == RUN]
    assert ficha == portada["coste"] == Decimal("0.1238")
