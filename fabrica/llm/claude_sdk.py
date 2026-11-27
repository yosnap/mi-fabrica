"""Proveedor con el SDK de Claude (`claude-agent-sdk`) y la suscripción de Claude de Paulo.

El SDK lanza el CLI de Claude Code ya instalado y con sesión iniciada. Cada llamada es una consulta
sin estado y aislada: sin herramientas, sin MCP, sin los CLAUDE.md, skills, hooks ni ajustes del
usuario, en un directorio temporal vacío y sin guardar la sesión en disco. Las claves de API y los
proveedores alternativos se vacían en el entorno del subproceso para que el CLI use la suscripción.

El consumo se anota como `suscripcion/{modelo}` con un coste estimado a precio de API: el
`total_cost_usd` del CLI o, si no viene, los tokens por la tabla de precios. Así cuenta para el tope
diario aunque la suscripción no cobre por llamada.

`max_tokens` se acepta por compatibilidad con `ClienteLLM`, pero el CLI no lo expone: manda el límite
del propio CLI.
"""

import asyncio
import json
import logging
import re
import shutil
import tempfile
import threading
import time
from collections.abc import Callable
from contextlib import aclosing
from decimal import Decimal
from pathlib import Path
from typing import Any, TypeVar

from pydantic import BaseModel, ValidationError

from fabrica.llm.consumo import calcular_coste, comprobar_tope, registrar_uso

log = logging.getLogger("fabrica.llm.claude_sdk")

T = TypeVar("T", bound=BaseModel)

SISTEMA = (
    "Eres un asistente de redacción. Responde exactamente a lo que se pide, sin preámbulos "
    "ni comentarios sobre ti."
)
# La salida estructurada del CLI usa una herramienta interna que reintenta por su cuenta si la
# salida no cumple el esquema: con tools=[] más turnos solo cuestan tokens.
MAX_TURNOS = 5
TIEMPO_MAX_CONSULTA = 300  # segundos por consulta al CLI
REINTENTOS = 3  # como mucho, tras el primer intento, con espera creciente
ESTADOS_REINTENTABLES = frozenset({429, 500, 529})
# Subtipos del CLI que significan que no consiguió una salida con la estructura pedida.
SUBTIPOS_SIN_ESTRUCTURA = frozenset({"error_max_turns", "error_max_structured_output_retries"})
# La cuota de la suscripción tarda horas en renovarse: reintentar no sirve de nada.
_CUOTA_AGOTADA = re.compile(
    r"usage limit|hit your (?:usage )?limit|limit reached|(?:weekly|session|5-hour) limit|quota",
    re.IGNORECASE,
)
# Vaciar estas variables obliga al CLI a usar la sesión de la suscripción.
ENTORNO_SUSCRIPCION = {
    "ANTHROPIC_API_KEY": "",
    "ANTHROPIC_AUTH_TOKEN": "",
    "ANTHROPIC_BASE_URL": "",
    "CLAUDE_CODE_USE_BEDROCK": "",
    "CLAUDE_CODE_USE_VERTEX": "",
}
CLI_POR_DEFECTO = Path.home() / ".local" / "bin" / "claude"


def _coste_estimado(
    modelo: str, total_cost_usd: float | None, entrada: int | None, salida: int | None
) -> Decimal | None:
    """Coste a precio de API: el del CLI si lo informa; si no, tokens por la tabla de precios.
    Con modelo sin precio o sin tokens devuelve None y avisa, sin inventar un importe."""
    if total_cost_usd is not None and total_cost_usd > 0:
        return Decimal(str(total_cost_usd))
    coste = calcular_coste(modelo, entrada, salida)
    if coste is None:
        log.warning("Sin coste estimado para %s: falta su precio o el uso de la llamada", modelo)
    return coste


class ErrorClaudeSDK(RuntimeError):
    """La consulta al CLI de Claude falló. Nunca incluye el prompt."""

    def __init__(self, mensaje: str, estado: int | None = None, subtipo: str | None = None) -> None:
        super().__init__(mensaje)
        self.estado = estado
        self.subtipo = subtipo


def _error_de_resultado(
    subtipo: str | None, estado: int | None, textos: list[str | None]
) -> ErrorClaudeSDK:
    """El error de un resultado fallido. Los textos del CLI solo se miran para reconocer la cuota
    agotada; nunca pasan al mensaje."""
    if any(t and _CUOTA_AGOTADA.search(t) for t in textos):
        return ErrorClaudeSDK(
            "Se ha agotado la cuota de la suscripción de Claude; no se reintenta hasta que se renueve",
            None,
            subtipo,
        )
    return ErrorClaudeSDK(
        f"Claude SDK falló (subtipo={subtipo}, api_error_status={estado})", estado, subtipo
    )


def _ruta_cli() -> str | None:
    """El CLI instalado por Paulo; si no aparece, el SDK usa el suyo propio."""
    encontrado = shutil.which("claude")
    if encontrado:
        return encontrado
    return str(CLI_POR_DEFECTO) if CLI_POR_DEFECTO.exists() else None


def _ejecutar_sincrono(corrutina: Callable[[], Any]) -> Any:
    """Ejecuta la corrutina aunque ya haya un bucle de eventos activo en este hilo."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(corrutina())
    resultado: dict[str, Any] = {}

    def en_hilo() -> None:
        try:
            resultado["valor"] = asyncio.run(corrutina())
        except BaseException as e:  # noqa: BLE001 - se relanza en el hilo que llama
            resultado["error"] = e

    hilo = threading.Thread(target=en_hilo, name="claude-sdk")
    hilo.start()
    hilo.join()
    if "error" in resultado:
        raise resultado["error"]
    return resultado["valor"]


def _extraer_json(texto: str) -> str:
    """El objeto JSON del texto, sin vallas de código ni frases alrededor."""
    t = texto.strip()
    if t.startswith("```"):
        t = t.split("\n", 1)[1] if "\n" in t else t
        t = t.rsplit("```", 1)[0].strip()
    inicio, fin = t.find("{"), t.rfind("}")
    if inicio != -1 and fin > inicio:
        return t[inicio : fin + 1]
    return t


class ClienteClaudeSDK:
    """Cumple `ClienteLLM` con consultas sin estado al CLI de Claude Code."""

    def __init__(self, cli: str | None = None, pausa: float = 5.0) -> None:
        self._cli = cli if cli is not None else _ruta_cli()
        self._pausa = pausa

    def _opciones(self, modelo: str, directorio: str, esquema: dict | None):
        from claude_agent_sdk import ClaudeAgentOptions

        return ClaudeAgentOptions(
            model=modelo,
            system_prompt=SISTEMA,
            tools=[],
            mcp_servers={},
            strict_mcp_config=True,
            setting_sources=[],
            permission_mode="dontAsk",
            max_turns=MAX_TURNOS,
            cwd=directorio,
            cli_path=self._cli,
            env=dict(ENTORNO_SUSCRIPCION),
            extra_args={"no-session-persistence": None},
            output_format={"type": "json_schema", "schema": esquema} if esquema else None,
        )

    def _consulta(self, prompt: str, modelo: str, esquema: dict | None):
        """Una consulta al CLI; devuelve el `ResultMessage` o lanza `ErrorClaudeSDK`."""
        from claude_agent_sdk import ClaudeSDKError, ResultError, ResultMessage, query

        # Fuera de la corrutina para que el resultado recibido antes de un `ResultError` (el SDK
        # entrega el mensaje con el error y después lanza) siga disponible para anotar su consumo.
        recibido: dict[str, ResultMessage] = {}

        async def consultar() -> None:
            with tempfile.TemporaryDirectory(prefix="fabrica-claude-") as directorio:
                # Al vencer el tiempo, `aclosing` cierra el generador y el SDK termina el CLI.
                async with asyncio.timeout(TIEMPO_MAX_CONSULTA):
                    opciones = self._opciones(modelo, directorio, esquema)
                    async with aclosing(query(prompt=prompt, options=opciones)) as mensajes:
                        async for mensaje in mensajes:
                            if isinstance(mensaje, ResultMessage):
                                recibido["final"] = mensaje

        try:
            _ejecutar_sincrono(consultar)
        except TimeoutError:
            raise ErrorClaudeSDK(
                f"Claude SDK no respondió en {TIEMPO_MAX_CONSULTA} s; se ha cancelado la consulta"
            ) from None
        except ResultError as e:
            if "final" in recibido:
                self._anotar(modelo, recibido["final"])
            raise _error_de_resultado(
                e.subtype, e.api_error_status, [e.result, *e.errors]
            ) from None
        except ClaudeSDKError as e:
            codigo = getattr(e, "exit_code", None)
            raise ErrorClaudeSDK(
                f"Claude SDK falló ({type(e).__name__}, salida={codigo})"
            ) from None
        final = recibido.get("final")
        if final is None:
            raise ErrorClaudeSDK("Claude SDK terminó sin mensaje de resultado")
        self._anotar(modelo, final)
        if final.is_error:
            raise _error_de_resultado(
                final.subtype, final.api_error_status, [final.result, *(final.errors or [])]
            )
        return final

    def _con_reintentos(self, prompt: str, modelo: str, esquema: dict | None):
        comprobar_tope()
        for intento in range(REINTENTOS + 1):
            try:
                return self._consulta(prompt, modelo, esquema)
            except ErrorClaudeSDK as e:
                if e.estado not in ESTADOS_REINTENTABLES or intento == REINTENTOS:
                    raise
                log.warning("Claude SDK respondió %s; reintento %d", e.estado, intento + 1)
                time.sleep(self._pausa * 2**intento)
        raise AssertionError("inalcanzable")

    @staticmethod
    def _anotar(modelo: str, final) -> None:
        uso = final.usage or {}
        salida = uso.get("output_tokens")
        partes = [
            uso.get(k)
            for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
        ]
        entrada = sum(p or 0 for p in partes) if any(p is not None for p in partes) else None
        coste = _coste_estimado(modelo, final.total_cost_usd, entrada, salida)
        registrar_uso(f"suscripcion/{modelo}", entrada, salida, coste=coste)

    def texto(self, prompt: str, modelo: str, max_tokens: int = 1024) -> str:
        final = self._con_reintentos(prompt, modelo, None)
        if not final.result:
            raise ErrorClaudeSDK(f"Claude SDK no devolvió texto (subtipo={final.subtype})")
        return final.result

    def estructurado(self, prompt: str, esquema: type[T], modelo: str, max_tokens: int = 2048) -> T:
        json_schema = esquema.model_json_schema()
        pedido = prompt
        esquema_json = json.dumps(json_schema, ensure_ascii=False)
        motivo = ""
        for _ in range(2):  # un reintento con el error si la estructura no es válida
            try:
                final = self._con_reintentos(pedido, modelo, json_schema)
            except ErrorClaudeSDK as e:
                if e.subtipo not in SUBTIPOS_SIN_ESTRUCTURA:
                    raise
                motivo = f"el CLI no la consiguió ({e.subtipo})"
                pedido = (
                    f"{prompt}\n\nResponde con un único objeto JSON que cumpla este esquema:\n"
                    f"{esquema_json}"
                )
                continue
            try:
                if final.structured_output is not None:
                    return esquema.model_validate(final.structured_output)
                return esquema.model_validate_json(_extraer_json(final.result or ""))
            except ValidationError as e:
                # El detalle (con trozos de la respuesta) solo va al modelo, nunca al error.
                campos = sorted({".".join(map(str, err["loc"])) or "raíz" for err in e.errors()})
                motivo = f"{e.error_count()} errores en: {', '.join(campos)}"
                pedido = (
                    f"{prompt}\n\nLa respuesta anterior no cumplía el esquema JSON pedido; "
                    f"corrígela. Errores:\n{e}\nEsquema:\n{esquema_json}"
                )
        raise ErrorClaudeSDK(f"Respuesta sin estructura válida ({motivo})")
