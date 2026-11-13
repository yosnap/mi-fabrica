"""Proveedor con el SDK de Claude (`claude-agent-sdk`) y la suscripción de Claude de Paulo.

El SDK lanza el CLI de Claude Code ya instalado y con sesión iniciada. Cada llamada es una consulta
sin estado y aislada: sin herramientas, sin MCP, sin los CLAUDE.md, skills, hooks ni ajustes del
usuario, en un directorio temporal vacío. Las claves de API se vacían en el entorno del subproceso
para que el CLI use la suscripción y no una clave heredada.

`max_tokens` se acepta por compatibilidad con `ClienteLLM`, pero el CLI no lo expone: manda el límite
del propio CLI.
"""

import asyncio
import json
import logging
import shutil
import tempfile
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, TypeVar

from pydantic import BaseModel, ValidationError

from fabrica.llm.consumo import registrar_uso

log = logging.getLogger("fabrica.llm.claude_sdk")

T = TypeVar("T", bound=BaseModel)

SISTEMA = (
    "Eres un asistente de redacción. Responde exactamente a lo que se pide, sin preámbulos "
    "ni comentarios sobre ti."
)
# La salida estructurada del CLI usa una herramienta interna: hacen falta al menos dos turnos.
MAX_TURNOS = 3
INTENTOS = 3
ESTADOS_REINTENTABLES = frozenset({429, 500, 529})
# Vaciar estas variables obliga al CLI a usar la sesión de la suscripción.
ENTORNO_SUSCRIPCION = {
    "ANTHROPIC_API_KEY": "",
    "ANTHROPIC_AUTH_TOKEN": "",
    "ANTHROPIC_BASE_URL": "",
}
CLI_POR_DEFECTO = Path.home() / ".local" / "bin" / "claude"


class ErrorClaudeSDK(RuntimeError):
    """La consulta al CLI de Claude falló. Nunca incluye el prompt."""

    def __init__(self, mensaje: str, estado: int | None = None) -> None:
        super().__init__(mensaje)
        self.estado = estado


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
            output_format={"type": "json_schema", "schema": esquema} if esquema else None,
        )

    def _consulta(self, prompt: str, modelo: str, esquema: dict | None):
        """Una consulta al CLI; devuelve el `ResultMessage` o lanza `ErrorClaudeSDK`."""
        from claude_agent_sdk import ClaudeSDKError, ResultError, ResultMessage, query

        async def consultar():
            final = None
            with tempfile.TemporaryDirectory(prefix="fabrica-claude-") as directorio:
                async for mensaje in query(
                    prompt=prompt, options=self._opciones(modelo, directorio, esquema)
                ):
                    if isinstance(mensaje, ResultMessage):
                        final = mensaje
            return final

        try:
            final = _ejecutar_sincrono(consultar)
        except ResultError as e:
            raise ErrorClaudeSDK(
                f"Claude SDK falló (subtipo={e.subtype}, api_error_status={e.api_error_status})",
                e.api_error_status,
            ) from None
        except ClaudeSDKError as e:
            codigo = getattr(e, "exit_code", None)
            raise ErrorClaudeSDK(
                f"Claude SDK falló ({type(e).__name__}, salida={codigo})"
            ) from None
        if final is None:
            raise ErrorClaudeSDK("Claude SDK terminó sin mensaje de resultado")
        self._anotar(modelo, final.usage)
        if final.is_error:
            raise ErrorClaudeSDK(
                f"Claude SDK falló (subtipo={final.subtype}, "
                f"api_error_status={final.api_error_status})",
                final.api_error_status,
            )
        return final

    def _con_reintentos(self, prompt: str, modelo: str, esquema: dict | None):
        for intento in range(INTENTOS):
            try:
                return self._consulta(prompt, modelo, esquema)
            except ErrorClaudeSDK as e:
                if e.estado not in ESTADOS_REINTENTABLES or intento == INTENTOS - 1:
                    raise
                log.warning("Claude SDK respondió %s; reintento %d", e.estado, intento + 1)
                time.sleep(self._pausa * (intento + 1))
        raise AssertionError("inalcanzable")

    @staticmethod
    def _anotar(modelo: str, uso: dict | None) -> None:
        uso = uso or {}
        salida = uso.get("output_tokens")
        partes = [
            uso.get(k)
            for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
        ]
        entrada = sum(p or 0 for p in partes) if any(p is not None for p in partes) else None
        registrar_uso(modelo, entrada, salida)

    def texto(self, prompt: str, modelo: str, max_tokens: int = 1024) -> str:
        final = self._con_reintentos(prompt, modelo, None)
        if not final.result:
            raise ErrorClaudeSDK(f"Claude SDK no devolvió texto (subtipo={final.subtype})")
        return final.result

    def estructurado(self, prompt: str, esquema: type[T], modelo: str, max_tokens: int = 2048) -> T:
        json_schema = esquema.model_json_schema()
        pedido = prompt
        ultimo: Exception | None = None
        for _ in range(2):  # un reintento con el error si la estructura no es válida
            final = self._con_reintentos(pedido, modelo, json_schema)
            try:
                if final.structured_output is not None:
                    return esquema.model_validate(final.structured_output)
                return esquema.model_validate_json(_extraer_json(final.result or ""))
            except ValidationError as e:
                ultimo = e
                pedido = (
                    f"{prompt}\n\nLa respuesta anterior no cumplía el esquema JSON pedido; "
                    f"corrígela. Errores:\n{e}\nEsquema:\n"
                    f"{json.dumps(json_schema, ensure_ascii=False)}"
                )
        raise ErrorClaudeSDK(f"Respuesta sin estructura válida: {ultimo}")
