import json

import httpx
import pytest
from pydantic import BaseModel

from fabrica.llm.clientes import ClienteOpenAICompat, ErrorProveedor, crear_cliente
from fabrica.settings import Settings, modelo_para, proveedor_activo


class Idea(BaseModel):
    titulo: str
    nota: int


def _ok(contenido: str) -> httpx.Response:
    return httpx.Response(200, json={"choices": [{"message": {"content": contenido}}]})


def _cliente(respuestas, vistos=None, reintentos=3) -> ClienteOpenAICompat:
    cola = iter(respuestas)

    def manejador(req: httpx.Request) -> httpx.Response:
        if vistos is not None:
            vistos.append(json.loads(req.content))
        return next(cola)

    return ClienteOpenAICompat(
        "clave",
        "https://api.kie.test/gemini-4-argon-openai/v1",
        httpx.MockTransport(manejador),
        json_en_prompt=True,
        reintentos=reintentos,
        pausa=0,
    )


def test_gemini_en_kie_usa_la_clave_de_kie_y_su_propia_ruta():
    a = Settings(llm_proveedor="kie_gemini", kie_api_key="k")
    assert proveedor_activo(a) == ("kie_gemini", "k", "https://api.kie.ai/gemini-4-argon-openai/v1")
    assert modelo_para("texto", a) == "gemini-4-argon-openai"
    assert modelo_para("razonamiento", a) == "gemini-4-argon-openai"


def test_crear_cliente_gemini_exige_la_clave_de_kie():
    with pytest.raises(ValueError, match="kie_gemini"):
        crear_cliente(Settings(llm_proveedor="kie_gemini", kie_api_key=""))


def test_pide_la_estructura_en_el_prompt_y_no_manda_response_format():
    vistos: list[dict] = []
    c = _cliente([_ok('```json\n{"titulo": "IA", "nota": 8}\n```')], vistos)
    assert c.estructurado("dame una", Idea, "m") == Idea(titulo="IA", nota=8)
    assert "response_format" not in vistos[0] and "nota" in vistos[0]["messages"][0]["content"]


def test_un_error_dentro_de_un_200_se_reintenta():
    error = httpx.Response(200, json={"code": 429, "msg": "demasiadas llamadas"})
    c = _cliente([error, error, _ok("hola")])
    assert c.texto("x", "m") == "hola"


def test_un_5xx_se_reintenta_y_un_error_persistente_se_notifica_sin_la_clave():
    c = _cliente([httpx.Response(500)] * 4, reintentos=3)
    with pytest.raises(ErrorProveedor) as e:
        c.texto("x", "m")
    assert "HTTP 500" in str(e.value) and "clave" not in str(e.value)


def test_json_roto_se_reintenta_una_vez_y_luego_falla():
    assert (
        _cliente([_ok("no es json"), _ok('{"titulo": "a", "nota": 1}')])
        .estructurado("x", Idea, "m")
        .nota
        == 1
    )
    with pytest.raises(RuntimeError, match="sin estructura"):
        _cliente([_ok("no"), _ok("tampoco")]).estructurado("x", Idea, "m")


def test_el_coste_de_gemini_se_calcula_con_el_precio_de_kie():
    from decimal import Decimal

    from fabrica.llm.consumo import calcular_coste

    assert calcular_coste("gemini-4-argon-openai", 1_000_000, 1_000_000) == Decimal("4.80")


def _responses(texto: str) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "output": [
                {"type": "reasoning", "content": []},
                {"type": "message", "content": [{"type": "output_text", "text": texto}]},
            ],
            "usage": {"input_tokens": 12, "output_tokens": 5},
        },
    )


def _cliente_gpt(respuestas, vistos=None) -> ClienteOpenAICompat:
    cola = iter(respuestas)

    def manejador(req: httpx.Request) -> httpx.Response:
        if vistos is not None:
            vistos.append((req.url.path, json.loads(req.content)))
        return next(cola)

    return ClienteOpenAICompat(
        "clave",
        "https://api.kie.test/openai/v1",
        httpx.MockTransport(manejador),
        json_en_prompt=True,
        reintentos=2,
        pausa=0,
        responses=True,
    )


def test_gpt_en_kie_usa_la_clave_de_kie_la_ruta_responses_y_sus_modelos():
    a = Settings(llm_proveedor="kie_gpt", kie_api_key="k")
    assert proveedor_activo(a) == ("kie_gpt", "k", "https://api.kie.ai/openai/v1")
    assert modelo_para("texto", a) == "gpt-6-1-terra"
    assert modelo_para("razonamiento", a) == "gpt-6-1-sol"


def test_gpt_llama_a_responses_sin_streaming_con_margen_para_el_razonamiento():
    vistos: list = []
    c = _cliente_gpt([_responses('{"titulo": "IA", "nota": 8}')], vistos)
    assert c.estructurado("dame una", Idea, "gpt-6-1-terra", 300) == Idea(titulo="IA", nota=8)
    ruta, cuerpo = vistos[0]
    assert ruta.endswith("/responses") and cuerpo["stream"] is False
    assert cuerpo["max_output_tokens"] > 300 and "nota" in cuerpo["input"]


def test_gpt_toma_solo_el_texto_del_mensaje_y_reintenta_si_llega_en_streaming_o_sin_texto():
    streaming = httpx.Response(200, text="event: response.created\n\n")  # no es JSON
    sin_texto = httpx.Response(
        200, json={"output": [{"type": "reasoning"}], "status": "incomplete"}
    )
    assert _cliente_gpt([streaming, sin_texto, _responses("hola")]).texto("x", "m") == "hola"


def test_el_coste_de_gpt_se_calcula_con_el_precio_de_kie():
    from decimal import Decimal

    from fabrica.llm.consumo import calcular_coste

    assert calcular_coste("gpt-6-1-terra", 1_000_000, 1_000_000) == Decimal("1.80")
    assert calcular_coste("gpt-6-1-sol", 1_000_000, 1_000_000) == Decimal("3.60")
