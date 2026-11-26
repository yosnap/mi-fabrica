"""Proveedor con el SDK de Claude: consulta aislada, estructura, errores, reintentos y consumo."""

import asyncio
from decimal import Decimal

import claude_agent_sdk
import pytest
from claude_agent_sdk import ResultError, ResultMessage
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


COLGADA = object()  # una consulta que no termina nunca
SIN_EXCEPCION = "sin_excepcion"  # un resultado con error tras el que el CLI sale con código 0


@pytest.fixture
def sdk(monkeypatch):
    """Sustituye `query` por respuestas preparadas y apunta las opciones de cada llamada.

    Como el SDK real, un resultado con error se entrega y después se lanza `ResultError`."""
    estado = {"respuestas": [], "opciones": [], "prompts": [], "pausas": [], "cerrada": False}

    async def query_falso(*, prompt, options=None, transport=None):
        estado["prompts"].append(prompt)
        estado["opciones"].append(options)
        respuesta = estado["respuestas"].pop(0)
        if respuesta is COLGADA:
            try:
                await asyncio.sleep(3600)
            finally:
                estado["cerrada"] = True
        if isinstance(respuesta, Exception):
            raise respuesta
        if isinstance(respuesta, tuple):
            yield respuesta[1]
            return
        yield respuesta
        if respuesta.is_error:
            raise ResultError(
                "Claude Code returned an error result",
                data={
                    "subtype": respuesta.subtype,
                    "is_error": True,
                    "api_error_status": respuesta.api_error_status,
                    "result": respuesta.result,
                    "errors": respuesta.errors,
                },
                exit_code=1,
            )

    monkeypatch.setattr(claude_agent_sdk, "query", query_falso)
    monkeypatch.setattr(claude_sdk.time, "sleep", estado["pausas"].append)
    return estado


@pytest.fixture
def usos(monkeypatch):
    filas: list[tuple] = []
    monkeypatch.setattr(claude_sdk, "registrar_uso", lambda *a, coste=None: filas.append(a))
    return filas


@pytest.fixture
def costes(monkeypatch):
    filas: list[tuple] = []
    monkeypatch.setattr(
        claude_sdk, "registrar_uso", lambda *a, coste=None: filas.append((*a, coste))
    )
    return filas


def test_estructurado_valida_structured_output_y_aisla_la_consulta(sdk, usos):
    sdk["respuestas"] = [_resultado(structured_output={"saludo": "hola"}, result="")]
    r = ClienteClaudeSDK(cli="/x/claude").estructurado("Saluda", Saludo, "claude-haiku-5-5")
    assert r == Saludo(saludo="hola")
    o = sdk["opciones"][0]
    assert o.tools == [] and o.mcp_servers == {} and o.strict_mcp_config
    assert o.setting_sources == [] and o.permission_mode == "dontAsk"
    assert o.model == "claude-haiku-5-5" and o.cli_path == "/x/claude"
    assert o.env == {
        "ANTHROPIC_API_KEY": "",
        "ANTHROPIC_AUTH_TOKEN": "",
        "ANTHROPIC_BASE_URL": "",
        "CLAUDE_CODE_USE_BEDROCK": "",
        "CLAUDE_CODE_USE_VERTEX": "",
    }
    assert o.extra_args == {"no-session-persistence": None}  # nada de la sesión queda en disco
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


def test_estructurado_sin_estructura_tras_el_reintento_falla_sin_la_respuesta(sdk, usos):
    sdk["respuestas"] = [
        _resultado(result='{"otro": "TEXTO DEL MODELO"}'),
        _resultado(result='{"otro": "TEXTO DEL MODELO"}'),
    ]
    with pytest.raises(ErrorClaudeSDK, match="sin estructura") as e:
        ClienteClaudeSDK().estructurado("p", Saludo, "m")
    assert "saludo" in str(e.value) and "TEXTO DEL MODELO" not in str(e.value)


@pytest.mark.parametrize("subtipo", ["error_max_turns", "error_max_structured_output_retries"])
def test_turnos_agotados_cuentan_como_fallo_de_estructura(sdk, usos, subtipo):
    sdk["respuestas"] = [
        _resultado(is_error=True, subtype=subtipo, result=""),
        _resultado(structured_output={"saludo": "ya"}),
    ]
    assert ClienteClaudeSDK().estructurado("Saluda", Saludo, "m").saludo == "ya"
    assert "único objeto JSON" in sdk["prompts"][1]
    sdk["respuestas"] = [_resultado(is_error=True, subtype=subtipo) for _ in range(2)]
    with pytest.raises(ErrorClaudeSDK, match=subtipo):
        ClienteClaudeSDK().estructurado("Saluda", Saludo, "m")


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
    assert usos == [("suscripcion/m", 115, 7)]  # la llamada fallida también consume


def test_resultado_con_error_sin_excepcion_tambien_falla(sdk, usos):
    sdk["respuestas"] = [(SIN_EXCEPCION, _resultado(is_error=True, api_error_status=401))]
    with pytest.raises(ErrorClaudeSDK, match="401"):
        ClienteClaudeSDK().texto("p", "m")


def test_consulta_colgada_se_corta_y_cierra_el_cli(sdk, usos, monkeypatch):
    monkeypatch.setattr(claude_sdk, "TIEMPO_MAX_CONSULTA", 0.05)
    sdk["respuestas"] = [COLGADA]
    with pytest.raises(ErrorClaudeSDK, match="no respondió en 0.05 s"):
        ClienteClaudeSDK().texto("p", "m")
    assert sdk["cerrada"] and len(sdk["prompts"]) == 1


def test_cuota_agotada_falla_sin_reintentar(sdk, usos):
    sdk["respuestas"] = [
        _resultado(
            is_error=True, api_error_status=429, result="Claude AI usage limit reached|1700000000"
        )
    ]
    with pytest.raises(ErrorClaudeSDK, match="agotado la cuota") as e:
        ClienteClaudeSDK().texto("p", "m")
    assert len(sdk["prompts"]) == 1 and "1700000000" not in str(e.value)


def test_excepcion_del_sdk_se_traduce(sdk, usos):
    sdk["respuestas"] = [claude_agent_sdk.CLINotFoundError("no está")]
    with pytest.raises(ErrorClaudeSDK, match="CLINotFoundError"):
        ClienteClaudeSDK().texto("p", "m")


def test_reintenta_429_529_y_500_como_mucho_tres_veces_con_espera_creciente(sdk, usos):
    sdk["respuestas"] = [
        _resultado(is_error=True, subtype="success", api_error_status=529),
        _resultado(is_error=True, subtype="success", api_error_status=429),
        _resultado(result="por fin"),
    ]
    assert ClienteClaudeSDK(pausa=1).texto("p", "m") == "por fin"
    sdk["respuestas"] = [_resultado(is_error=True, api_error_status=500) for _ in range(4)]
    sdk["pausas"].clear()
    with pytest.raises(ErrorClaudeSDK, match="500"):
        ClienteClaudeSDK(pausa=1).texto("p", "m")
    assert len(sdk["prompts"]) == 3 + 4 and sdk["pausas"] == [1, 2, 4]


def test_registra_el_uso_con_la_cache_como_entrada(sdk, usos):
    sdk["respuestas"] = [_resultado(result="x"), _resultado(result="y", usage=None)]
    ClienteClaudeSDK().texto("p", "claude-sonnet-5-5")
    ClienteClaudeSDK().texto("p", "claude-sonnet-5-5")
    assert usos == [
        ("suscripcion/claude-sonnet-5-5", 115, 7),
        ("suscripcion/claude-sonnet-5-5", None, None),
    ]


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


def test_coste_estimado_desde_total_cost_usd(sdk, costes):
    sdk["respuestas"] = [_resultado(result="x", total_cost_usd=0.0123)]
    ClienteClaudeSDK().texto("p", "modelo-desconocido")
    assert costes == [("suscripcion/modelo-desconocido", 115, 7, Decimal("0.0123"))]


def test_coste_estimado_desde_tokens_si_no_hay_total(sdk, costes):
    sdk["respuestas"] = [
        _resultado(result="x", total_cost_usd=0),
        _resultado(result="y", total_cost_usd=None),
    ]
    ClienteClaudeSDK().texto("p", "claude-sonnet-5-5")
    ClienteClaudeSDK().texto("p", "claude-sonnet-5-5")
    esperado = Decimal(115 * 3 + 7 * 15) / Decimal(1_000_000)
    assert [c[3] for c in costes] == [esperado, esperado]


def test_modelo_desconocido_sin_total_deja_coste_none_y_avisa(sdk, costes, caplog):
    sdk["respuestas"] = [_resultado(result="x")]
    with caplog.at_level("WARNING", logger="fabrica.llm.claude_sdk"):
        ClienteClaudeSDK().texto("p", "modelo-raro")
    assert costes == [("suscripcion/modelo-raro", 115, 7, None)]
    assert "modelo-raro" in caplog.text


def test_el_tope_salta_tras_acumular_coste_estimado_del_sdk(sdk, monkeypatch, tmp_path):
    from fabrica.llm import consumo

    monkeypatch.setenv("FABRICA_PERFILES_DIR", str(tmp_path))
    monkeypatch.setenv("FABRICA_PERFIL", "uno")
    (tmp_path / "uno").mkdir()
    (tmp_path / "uno" / "perfil.toml").write_text(
        'nombre = "N"\nhermes = "h"\nnicho = "n"\nperfil = "p"\ntope_diario_usd = 0.02\n',
        encoding="utf-8",
    )
    acumulado = [Decimal(0)]

    def guardar(run_id, estacion, modelo, ent, sal, coste):
        acumulado[0] += coste or 0

    monkeypatch.setattr("fabrica.estado.repositorio.guardar_consumo", guardar)
    monkeypatch.setattr(
        "fabrica.estado.repositorio.coste_del_dia", lambda dia, zona, perfil=None: acumulado[0]
    )
    sdk["respuestas"] = [_resultado(result="a", total_cost_usd=0.015)] * 2
    cliente = ClienteClaudeSDK()
    cliente.texto("p", "claude-sonnet-5-5")  # 0.015 < 0.02: pasa
    cliente.texto("p", "claude-sonnet-5-5")  # pasa y acumula 0.03
    with pytest.raises(consumo.TopeDiarioSuperado):
        cliente.texto("p", "claude-sonnet-5-5")
    assert len(sdk["prompts"]) == 2
