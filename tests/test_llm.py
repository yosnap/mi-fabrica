import json

import httpx
import pytest
from pydantic import BaseModel

from fabrica.llm.clientes import ClienteOpenAICompat, _extraer_json, crear_cliente
from fabrica.settings import Settings


class Angulo(BaseModel):
    titulo: str
    puntuacion: int


def _cliente(manejador) -> ClienteOpenAICompat:
    return ClienteOpenAICompat("clave", "https://proveedor.test/v1", httpx.MockTransport(manejador))


def _respuesta(contenido: str) -> httpx.Response:
    return httpx.Response(200, json={"choices": [{"message": {"content": contenido}}]})


def test_texto_envia_bearer_y_modelo():
    vistos = {}

    def manejador(req: httpx.Request) -> httpx.Response:
        vistos["auth"] = req.headers["authorization"]
        vistos["url"] = str(req.url)
        vistos["modelo"] = json.loads(req.content)["model"]
        return _respuesta("hola")

    assert _cliente(manejador).texto("di hola", "m1") == "hola"
    assert vistos == {
        "auth": "Bearer clave",
        "url": "https://proveedor.test/v1/chat/completions",
        "modelo": "m1",
    }


def test_estructurado_con_json_schema():
    c = _cliente(lambda req: _respuesta('{"titulo": "IA", "puntuacion": 8}'))
    assert c.estructurado("dame uno", Angulo, "m1") == Angulo(titulo="IA", puntuacion=8)


def test_estructurado_cae_a_prompt_si_no_admite_json_schema():
    llamadas = []

    def manejador(req: httpx.Request) -> httpx.Response:
        cuerpo = json.loads(req.content)
        llamadas.append("response_format" in cuerpo)
        if "response_format" in cuerpo:
            return httpx.Response(400, json={"error": "no soportado"})
        return _respuesta('```json\n{"titulo": "IA", "puntuacion": 7}\n```')

    assert _cliente(manejador).estructurado("dame uno", Angulo, "m1").puntuacion == 7
    assert llamadas == [True, False]


def test_extraer_json_quita_vallas():
    assert _extraer_json('```json\n{"a": 1}\n```') == '{"a": 1}'
    assert _extraer_json('{"a": 1}') == '{"a": 1}'


def test_falta_clave_o_url():
    with pytest.raises(ValueError, match="clave"):
        crear_cliente(Settings(_env_file=None, llm_proveedor="openrouter"))
    with pytest.raises(ValueError, match="OPENAI_COMPAT_BASE_URL"):
        crear_cliente(
            Settings(_env_file=None, llm_proveedor="openai_compat", openai_compat_api_key="k")
        )


def test_cliente_anthropic_reserva_tokens_para_el_razonamiento():
    from types import SimpleNamespace

    from fabrica.llm.clientes import RESERVA_RAZONAMIENTO, ClienteAnthropic

    vistos = {}

    def crear(**kw):
        vistos.update(kw)
        bloques = [SimpleNamespace(type="thinking"), SimpleNamespace(type="text", text="hola")]
        return SimpleNamespace(content=bloques)

    c = ClienteAnthropic("openrouter", "k", "https://x.test")
    c._c = SimpleNamespace(messages=SimpleNamespace(create=crear))
    assert c.texto("di hola", "m", max_tokens=100) == "hola"  # ignora el bloque de razonamiento
    assert vistos["max_tokens"] == 100 + RESERVA_RAZONAMIENTO


def test_anthropic_sin_estructura_da_un_error_claro():
    from types import SimpleNamespace

    from fabrica.llm.clientes import ClienteAnthropic

    c = ClienteAnthropic("anthropic", "clave", "https://api.test")
    c._c = SimpleNamespace(
        messages=SimpleNamespace(
            parse=lambda **kw: SimpleNamespace(parsed_output=None, stop_reason="max_tokens")
        )
    )
    with pytest.raises(RuntimeError, match="stop_reason=max_tokens"):
        c.estructurado("p", Angulo, "m")
