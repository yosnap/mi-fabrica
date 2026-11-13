"""Coste, extracción de uso por cliente y tolerancia a fallos al registrar el consumo."""

from decimal import Decimal
from types import SimpleNamespace

import httpx
import pytest
from pydantic import BaseModel

from fabrica.estado.repositorio import guardar_consumo as guardar_consumo_real
from fabrica.llm import consumo
from fabrica.llm.clientes import ClienteAnthropic, ClienteOpenAICompat
from fabrica.llm.consumo import atribuir, calcular_coste, subestacion
from fabrica.settings import MODELOS


class Forma(BaseModel):
    x: int


@pytest.fixture
def guardados(monkeypatch):
    """Intercepta la escritura en base de datos y apunta lo que se registraría."""
    filas: list[tuple] = []
    monkeypatch.setattr("fabrica.estado.repositorio.guardar_consumo", lambda *a: filas.append(a))
    return filas


def test_todos_los_modelos_configurados_tienen_precio():
    for proveedor in ("claude_sdk", "anthropic", "openrouter"):
        for modelo in MODELOS[proveedor].values():
            assert modelo in consumo.PRECIOS_USD_POR_MILLON


def test_calcula_el_coste_por_millon_de_tokens():
    consumo.PRECIOS_USD_POR_MILLON["m-prueba"] = (Decimal(3), Decimal(15))
    try:
        assert calcular_coste("m-prueba", 1_000_000, 100_000) == Decimal("4.5")
        assert calcular_coste("m-prueba", 0, 0) == Decimal(0)
    finally:
        del consumo.PRECIOS_USD_POR_MILLON["m-prueba"]


def test_sin_precio_o_sin_uso_el_coste_es_null():
    assert calcular_coste("modelo-desconocido", 10, 10) is None
    modelo = next(iter(consumo.PRECIOS_USD_POR_MILLON))
    assert calcular_coste(modelo, None, 5) is None
    assert calcular_coste(modelo, 5, None) is None


def test_fuera_de_corrida_se_registra_sin_run_id(guardados):
    consumo.registrar_uso("m", 1, 2)
    with subestacion("panel"):
        consumo.registrar_uso("m", 3, 4)
    assert [(f[0], f[1], f[3], f[4]) for f in guardados] == [
        (None, "fuera_de_corrida", 1, 2),
        (None, "panel", 3, 4),
    ]


def test_fuera_de_corrida_sin_la_migracion_aplicada_solo_avisa(monkeypatch, caplog):
    def sin_migracion(*a):
        raise RuntimeError('null value in column "run_id" violates not-null constraint')

    monkeypatch.setattr("fabrica.estado.repositorio.guardar_consumo", sin_migracion)
    with caplog.at_level("WARNING", logger="fabrica.consumo"):
        consumo.registrar_uso("m", 1, 2)  # no lanza
    assert "No se pudo registrar el consumo" in caplog.text


def test_se_atribuye_a_la_corrida_y_estacion_y_la_subestacion_solo_cambia_el_nombre(guardados):
    with atribuir("r1", "guion"):
        consumo.registrar_uso("modelo-x", 10, 20)
        with subestacion("juez_guion"):
            consumo.registrar_uso("modelo-x", 1, 2)
        consumo.registrar_uso("modelo-x", 3, 4)
    consumo.registrar_uso("modelo-x", 5, 6)  # fuera del bloque: sin corrida
    assert [(f[0], f[1], f[3], f[4]) for f in guardados] == [
        ("r1", "guion", 10, 20),
        ("r1", "juez_guion", 1, 2),
        ("r1", "guion", 3, 4),
        (None, "fuera_de_corrida", 5, 6),
    ]
    assert guardados[0][5] is None  # modelo sin precio: nunca se inventa el coste


def test_un_fallo_al_registrar_no_tumba_la_llamada(monkeypatch, caplog):
    def roto(*a):
        raise RuntimeError("base caída")

    monkeypatch.setattr("fabrica.estado.repositorio.guardar_consumo", roto)
    with caplog.at_level("WARNING", logger="fabrica.consumo"), atribuir("r1", "guion"):
        consumo.registrar_uso("m", 1, 2)  # no lanza
    assert "No se pudo registrar el consumo" in caplog.text


def test_un_fallo_de_conexion_avisa_sin_el_host_ni_el_usuario(monkeypatch, caplog):
    import psycopg

    def sin_base(*a):
        raise psycopg.OperationalError('connection to server at "pooler.test", user "usuario.x"')

    monkeypatch.setattr("fabrica.estado.repositorio.guardar_consumo", sin_base)
    with caplog.at_level("WARNING", logger="fabrica.consumo"):
        consumo.registrar_uso("m", 1, 2)  # no lanza
    assert "OperationalError" in caplog.text
    assert "pooler.test" not in caplog.text and "usuario.x" not in caplog.text


def test_fuera_de_corrida_se_guarda_con_un_solo_intento_corto(monkeypatch):
    from contextlib import contextmanager

    from fabrica.estado import repositorio as repo

    llamadas: list[dict] = []

    @contextmanager
    def conexion_falsa(**k):
        llamadas.append(k)
        yield SimpleNamespace(execute=lambda *a: None)

    monkeypatch.setattr(repo, "conexion", conexion_falsa)
    guardar_consumo_real(None, "fuera_de_corrida", "m", 1, 2, None)
    guardar_consumo_real("r1", "guion", "m", 1, 2, None)
    assert llamadas == [{"intentos": 1, "espera": 3}, {}]


def test_el_consumo_de_la_suscripcion_no_tiene_coste():
    assert calcular_coste("suscripcion/claude-sonnet-5-5", 1000, 1000) is None


def _openai(cuerpo: dict) -> ClienteOpenAICompat:
    return ClienteOpenAICompat(
        "clave",
        "https://p.test/v1",
        httpx.MockTransport(lambda req: httpx.Response(200, json=cuerpo)),
    )


def test_openai_compat_toma_el_uso_de_la_respuesta(guardados):
    c = _openai(
        {
            "choices": [{"message": {"content": "hola"}}],
            "usage": {"prompt_tokens": 12, "completion_tokens": 34},
        }
    )
    with atribuir("r1", "carrusel"):
        assert c.texto("hola", "m1") == "hola"
    assert [(f[2], f[3], f[4]) for f in guardados] == [("m1", 12, 34)]


def test_openai_compat_sin_uso_registra_null_y_no_falla(guardados):
    c = _openai({"choices": [{"message": {"content": '{"x": 1}'}}]})
    with atribuir("r1", "carrusel"):
        assert c.estructurado("dame", Forma, "m1") == Forma(x=1)
    assert [(f[3], f[4], f[5]) for f in guardados] == [(None, None, None)]


def _anthropic(parse: bool, uso) -> ClienteAnthropic:
    c = ClienteAnthropic("anthropic", "k", "https://api.test")
    r = SimpleNamespace(
        content=[SimpleNamespace(type="text", text="hola")],
        parsed_output=Forma(x=1),
        stop_reason="end_turn",
        usage=uso,
    )
    c._c = SimpleNamespace(messages=SimpleNamespace(create=lambda **k: r, parse=lambda **k: r))
    return c


def test_anthropic_toma_el_uso_en_texto_y_estructurado(guardados):
    c = _anthropic(False, SimpleNamespace(input_tokens=100, output_tokens=50))
    with atribuir("r1", "guia"):
        assert c.texto("hola", "claude-sonnet-5-5") == "hola"
        assert c.estructurado("dame", Forma, "claude-sonnet-5-5") == Forma(x=1)
    assert [(f[3], f[4]) for f in guardados] == [(100, 50), (100, 50)]
    assert guardados[0][5] == Decimal("0.00105")


def test_anthropic_sin_uso_registra_null(guardados):
    c = _anthropic(False, None)
    with atribuir("r1", "guia"):
        c.texto("hola", "claude-sonnet-5-5")
    assert [(f[3], f[4], f[5]) for f in guardados] == [(None, None, None)]
