import json

import anthropic
import httpx2
import pytest
from pydantic import BaseModel

from fabrica.llm.clientes import ClienteAnthropic, crear_cliente
from fabrica.settings import Settings, modelo_para, proveedor_activo


class Angulo(BaseModel):
    titulo: str
    puntuacion: int


def _respuesta(texto: str) -> httpx2.Response:
    return httpx2.Response(
        200,
        json={
            "id": "m1",
            "type": "message",
            "role": "assistant",
            "model": "claude-sonnet-5-5",
            "content": [{"type": "text", "text": texto}],
            "stop_reason": "end_turn",
            "usage": {"input_tokens": 3, "output_tokens": 5},
        },
    )


def _kie(respuestas: list[str], vistos: list[httpx2.Request]) -> ClienteAnthropic:
    cola = iter(respuestas)

    def manejador(req: httpx2.Request) -> httpx2.Response:
        vistos.append(req)
        return _respuesta(next(cola))

    cliente = ClienteAnthropic("kie", "clave-de-prueba", "https://api.kie.test/anthropic")
    cliente._c = anthropic.Anthropic(
        auth_token="clave-de-prueba",
        base_url="https://api.kie.test/anthropic",
        http_client=httpx2.Client(transport=httpx2.MockTransport(manejador)),
    )
    return cliente


def test_kie_es_un_proveedor_con_su_url_y_sus_modelos():
    a = Settings(llm_proveedor="kie", kie_api_key="k")
    assert proveedor_activo(a) == ("kie", "k", "https://api.kie.ai/anthropic")
    assert modelo_para("texto", a) == "claude-sonnet-5-5"
    assert modelo_para("razonamiento", a) == "claude-opus-5-5"


def test_openrouter_sigue_disponible_como_alternativa():
    a = Settings(llm_proveedor="openrouter", openrouter_api_key="k")
    assert proveedor_activo(a)[0] == "openrouter"
    assert modelo_para("texto", a) == "anthropic/claude-sonnet-5.5"


def test_crear_cliente_kie_exige_su_clave():
    with pytest.raises(ValueError, match="kie"):
        crear_cliente(Settings(llm_proveedor="kie", kie_api_key=""))


def test_kie_autentica_con_bearer_y_pide_la_estructura_en_el_prompt():
    vistos: list[httpx2.Request] = []
    c = _kie(['{"titulo": "IA", "puntuacion": 8}'], vistos)
    assert c.estructurado("dame uno", Angulo, "claude-sonnet-5-5") == Angulo(
        titulo="IA", puntuacion=8
    )
    cuerpo = json.loads(vistos[0].content)
    assert vistos[0].headers["authorization"] == "Bearer clave-de-prueba"
    assert "output_format" not in cuerpo and "puntuacion" in cuerpo["messages"][0]["content"]


def test_kie_acepta_el_json_dentro_de_vallas_de_codigo():
    c = _kie(['```json\n{"titulo": "IA", "puntuacion": 8}\n```'], [])
    assert c.estructurado("x", Angulo, "m").puntuacion == 8


def test_kie_reintenta_una_vez_si_el_json_no_vale():
    vistos: list[httpx2.Request] = []
    c = _kie(["titulo = 'IA'", '{"titulo": "IA", "puntuacion": 8}'], vistos)
    assert c.estructurado("x", Angulo, "m").titulo == "IA"
    assert (
        len(vistos) == 2 and "corrígelo" in json.loads(vistos[1].content)["messages"][0]["content"]
    )


def test_kie_falla_con_claridad_si_el_json_sigue_mal():
    c = _kie(["no es json", "tampoco"], [])
    with pytest.raises(RuntimeError, match="sin estructura válida"):
        c.estructurado("x", Angulo, "m")
