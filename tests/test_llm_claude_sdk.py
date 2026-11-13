"""Proveedor con el SDK de Claude: consulta aislada, estructura, errores, reintentos y consumo."""

import asyncio

import claude_agent_sdk
import pytest
from claude_agent_sdk import ResultMessage
from pydantic import BaseModel

from fabrica.llm import claude_sdk
from fabrica.llm.claude_sdk import ClienteClaudeSDK, ErrorClaudeSDK
from fabrica.llm.clientes import crear_cliente
from fabrica.settings import Settings, modelo_para, proveedor_listo


class Saludo(BaseModel):
    saludo: str


def _resultado(**kw) -> ResultMessage:
    base = {
        "subtype": "success",
        "duration_ms": 1,
        "duration_api_ms": 1,
        "is_error": False,
        "num_turns": 1,
        "session_id": "s",
        "usage": {
            "input_tokens": 10,
            "cache_read_input_tokens": 100,
            "cache_creation_input_tokens": 5,
            "output_tokens": 7,
        },
    }
    return ResultMessage(**{**base, **kw})


@pytest.fixture
def sdk(monkeypatch):
    """Sustituye `query` por respuestas preparadas y apunta las opciones de cada llamada."""
    estado = {"respuestas": [], "opciones": [], "prompts": []}

    async def query_falso(*, prompt, options=None, transport=None):
        estado["prompts"].append(prompt)
        estado["opciones"].append(options)
        respuesta = estado["respuestas"].pop(0)
        if isinstance(respuesta, Exception):
            raise respuesta
        yield respuesta

    monkeypatch.setattr(claude_agent_sdk, "query", query_falso)
    monkeypatch.setattr(claude_sdk.time, "sleep", lambda s: None)
    return estado


@pytest.fixture
def usos(monkeypatch):
    filas: list[tuple] = []
    monkeypatch.setattr(claude_sdk, "registrar_uso", lambda *a: filas.append(a))
    return filas


def test_estructurado_valida_structured_output_y_aisla_la_consulta(sdk, usos):
    sdk["respuestas"] = [_resultado(structured_output={"saludo": "hola"}, result="")]
    r = ClienteClaudeSDK(cli="/x/claude").estructurado("Saluda", Saludo, "claude-haiku-5-5")
    assert r == Saludo(saludo="hola")
    o = sdk["opciones"][0]
    assert o.tools == [] and o.mcp_servers == {} and o.strict_mcp_config
    assert o.setting_sources == [] and o.permission_mode == "dontAsk"
    assert o.model == "claude-haiku-5-5" and o.cli_path == "/x/claude"
    assert o.env == {"ANTHROPIC_API_KEY": "", "ANTHROPIC_AUTH_TOKEN": "", "ANTHROPIC_BASE_URL": ""}
    assert o.output_format == {"type": "json_schema", "schema": Saludo.model_json_schema()}
    assert "fabrica-claude-" in str(o.cwd)


def test_estructurado_extrae_el_json_del_resultado(sdk, usos):
    sdk["respuestas"] = [_resultado(result='Aquí va:\n```json\n{"saludo": "buenas"}\n```')]
    assert ClienteClaudeSDK().estructurado("p", Saludo, "m").saludo == "buenas"


def test_estructurado_reintenta_una_vez_con_el_error(sdk, usos):
    sdk["respuestas"] = [
        _resultado(result='{"otro": 1}'),
        _resultado(structured_output={"saludo": "ya"}),
    ]
    assert ClienteClaudeSDK().estructurado("Saluda", Saludo, "m").saludo == "ya"
    assert "no cumplía el esquema" in sdk["prompts"][1]


def test_estructurado_sin_estructura_tras_el_reintento_falla(sdk, usos):
    sdk["respuestas"] = [_resultado(result="nada"), _resultado(result="tampoco")]
    with pytest.raises(ErrorClaudeSDK, match="sin estructura"):
        ClienteClaudeSDK().estructurado("p", Saludo, "m")


def test_texto_devuelve_el_resultado(sdk, usos):
    sdk["respuestas"] = [_resultado(result="hola")]
    assert ClienteClaudeSDK().texto("p", "m") == "hola"
    assert sdk["opciones"][0].output_format is None


def test_error_de_api_lanza_sin_el_prompt(sdk, usos):
    sdk["respuestas"] = [
        _resultado(is_error=True, subtype="error_during_execution", api_error_status=401)
    ]
    with pytest.raises(ErrorClaudeSDK) as e:
        ClienteClaudeSDK().texto("PROMPT SECRETO", "m")
    assert "error_during_execution" in str(e.value) and "401" in str(e.value)
    assert "PROMPT SECRETO" not in str(e.value)
    assert len(sdk["prompts"]) == 1  # 401 no se reintenta


def test_excepcion_del_sdk_se_traduce(sdk, usos):
    sdk["respuestas"] = [claude_agent_sdk.CLINotFoundError("no está")]
    with pytest.raises(ErrorClaudeSDK, match="CLINotFoundError"):
        ClienteClaudeSDK().texto("p", "m")


def test_reintenta_429_529_y_500_hasta_tres_veces(sdk, usos):
    sdk["respuestas"] = [
        _resultado(is_error=True, subtype="success", api_error_status=529),
        _resultado(is_error=True, subtype="success", api_error_status=429),
        _resultado(result="por fin"),
    ]
    assert ClienteClaudeSDK().texto("p", "m") == "por fin"
    sdk["respuestas"] = [_resultado(is_error=True, api_error_status=500) for _ in range(3)]
    with pytest.raises(ErrorClaudeSDK, match="500"):
        ClienteClaudeSDK().texto("p", "m")


def test_registra_el_uso_con_la_cache_como_entrada(sdk, usos):
    sdk["respuestas"] = [_resultado(result="x"), _resultado(result="y", usage=None)]
    ClienteClaudeSDK().texto("p", "claude-sonnet-5-5")
    ClienteClaudeSDK().texto("p", "claude-sonnet-5-5")
    assert usos == [("claude-sonnet-5-5", 115, 7), ("claude-sonnet-5-5", None, None)]


def test_funciona_con_un_bucle_de_eventos_activo(sdk, usos):
    sdk["respuestas"] = [_resultado(result="desde un bucle")]

    async def dentro():
        return ClienteClaudeSDK().texto("p", "m")

    assert asyncio.run(dentro()) == "desde un bucle"


def test_crear_cliente_con_claude_sdk_no_pide_clave():
    nombre, cliente = crear_cliente(Settings(_env_file=None, llm_proveedor="claude_sdk"))
    assert nombre == "claude_sdk" and isinstance(cliente, ClienteClaudeSDK)


def test_por_defecto_el_proveedor_es_claude_sdk_y_esta_listo():
    a = Settings(_env_file=None)
    nombre, cliente = crear_cliente(a)
    assert nombre == "claude_sdk" and isinstance(cliente, ClienteClaudeSDK)
    assert proveedor_listo(a)
    assert modelo_para("simple", a) == "claude-haiku-5-5"
    assert modelo_para("razonamiento", a) == "claude-sonnet-5-5"
    assert not proveedor_listo(Settings(_env_file=None, llm_proveedor="kie", kie_api_key=""))
