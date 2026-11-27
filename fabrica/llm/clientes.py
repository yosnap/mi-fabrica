"""Acceso a modelos de lenguaje con el proveedor activo (`LLM_PROVEEDOR`).

Proveedor por defecto: el SDK de Claude con la suscripción (`claude_sdk.py`). Además, dos protocolos
por HTTP: estilo Anthropic (Anthropic directo y OpenRouter) y estilo OpenAI
(`/chat/completions`, para proveedores compatibles). El resto de la fábrica solo ve
`texto` y `estructurado`.
"""

import json
import time
from typing import Protocol, TypeVar

import anthropic
import httpx
from pydantic import BaseModel, ValidationError

from fabrica.llm.consumo import comprobar_tope, registrar_uso
from fabrica.settings import Settings, cargar, proveedor_activo

# Los modelos razonan antes de responder y ese razonamiento no se puede desactivar: gasta del mismo
# límite de salida. Sin reserva, una respuesta larga se corta a medias. El límite es un tope, no un coste.
RESERVA_RAZONAMIENTO = 10000
REINTENTOS_KIE = 6

T = TypeVar("T", bound=BaseModel)


class ClienteLLM(Protocol):
    def texto(self, prompt: str, modelo: str, max_tokens: int = 1024) -> str: ...

    def estructurado(
        self, prompt: str, esquema: type[T], modelo: str, max_tokens: int = 2048
    ) -> T: ...


class ClienteAnthropic:
    """Anthropic directo (x-api-key), OpenRouter o KIE (Bearer), todos con el protocolo de Anthropic.

    KIE no aplica la salida estructurada nativa (devuelve texto suelto), así que allí el esquema se
    pide dentro del prompt y se valida aquí."""

    def __init__(self, nombre: str, clave: str, url: str) -> None:
        self._json_en_prompt = nombre == "kie"
        if nombre in ("openrouter", "kie"):
            # KIE devuelve 500 de forma intermitente (hasta la mitad de las llamadas con algunos modelos).
            reintentos = REINTENTOS_KIE if nombre == "kie" else 2
            self._c = anthropic.Anthropic(auth_token=clave, base_url=url, max_retries=reintentos)
        else:
            self._c = anthropic.Anthropic(api_key=clave, base_url=url)

    @staticmethod
    def _anotar(modelo: str, respuesta) -> None:
        uso = getattr(respuesta, "usage", None)
        registrar_uso(
            modelo, getattr(uso, "input_tokens", None), getattr(uso, "output_tokens", None)
        )

    def texto(self, prompt: str, modelo: str, max_tokens: int = 1024) -> str:
        comprobar_tope()
        r = self._c.messages.create(
            model=modelo,
            max_tokens=max_tokens + RESERVA_RAZONAMIENTO,
            messages=[{"role": "user", "content": prompt}],
        )
        self._anotar(modelo, r)
        return next(b.text for b in r.content if b.type == "text")

    def _estructurado_por_json(
        self, prompt: str, esquema: type[T], modelo: str, max_tokens: int
    ) -> T:
        instruccion = (
            f"{prompt}\n\nResponde únicamente con un objeto JSON válido que cumpla este esquema, "
            "sin texto extra ni bloques de código:\n"
            f"{json.dumps(esquema.model_json_schema(), ensure_ascii=False)}"
        )
        ultimo: ValidationError | None = None
        for _ in range(2):  # un reintento: el modelo a veces rompe el JSON
            texto = self.texto(instruccion, modelo, max_tokens)
            try:
                return esquema.model_validate_json(_extraer_json(texto))
            except ValidationError as e:
                ultimo = e
                instruccion += (
                    "\n\nLa respuesta anterior no era un JSON válido para el esquema; corrígelo."
                )
        raise RuntimeError(f"Respuesta sin estructura válida: {ultimo}")

    def estructurado(self, prompt: str, esquema: type[T], modelo: str, max_tokens: int = 2048) -> T:
        if self._json_en_prompt:
            return self._estructurado_por_json(prompt, esquema, modelo, max_tokens)
        comprobar_tope()
        r = self._c.messages.parse(
            model=modelo,
            max_tokens=max_tokens + RESERVA_RAZONAMIENTO,
            messages=[{"role": "user", "content": prompt}],
            output_format=esquema,
        )
        self._anotar(modelo, r)
        if r.parsed_output is None:  # respuesta cortada por max_tokens o rechazada por el modelo
            raise RuntimeError(f"Respuesta sin estructura (stop_reason={r.stop_reason})")
        return r.parsed_output


class ErrorProveedor(RuntimeError):
    """El proveedor respondió con un error dentro de un cuerpo HTTP 200 (lo hace KIE)."""


class ClienteOpenAICompat:
    """Proveedores con el protocolo de OpenAI. Usa httpx para no añadir otra dependencia.

    `json_en_prompt` pide la estructura dentro del prompt (sin `response_format`), para proveedores que
    no la aplican; `reintentos` repite la llamada si falla de red, con 5xx o con un error en el cuerpo."""

    def __init__(
        self,
        clave: str,
        url: str,
        transporte: httpx.BaseTransport | None = None,
        json_en_prompt: bool = False,
        reintentos: int = 0,
        pausa: float = 2.0,
        responses: bool = False,
    ) -> None:
        self._http = httpx.Client(
            base_url=url.rstrip("/"),
            headers={"Authorization": f"Bearer {clave}"},
            timeout=120,
            transport=transporte,
        )
        self._json_en_prompt = json_en_prompt
        self._responses = responses
        self._reintentos = reintentos
        self._pausa = pausa

    def _peticion(self, cuerpo: dict) -> tuple[str, dict]:
        """(ruta, cuerpo) según el protocolo: chat clásico o «Responses» de OpenAI."""
        if not self._responses:
            return "/chat/completions", cuerpo
        pregunta = cuerpo["messages"][0]["content"]
        # El razonamiento de estos modelos gasta del mismo límite de salida: se deja margen.
        return "/responses", {
            "model": cuerpo["model"],
            "input": pregunta,
            "max_output_tokens": cuerpo["max_tokens"] + RESERVA_RAZONAMIENTO,
            "stream": False,  # KIE responde por SSE si no se pide expresamente lo contrario
        }

    @staticmethod
    def _leer(datos: dict, responses: bool) -> tuple[str, int | None, int | None]:
        """(texto, tokens de entrada, tokens de salida) de la respuesta."""
        uso = datos.get("usage") or {}
        if responses:
            textos = [
                c.get("text", "")
                for o in datos.get("output", [])
                if o.get("type") == "message"
                for c in o.get("content", [])
                if c.get("type") == "output_text"
            ]
            if not textos:
                raise ErrorProveedor(f"sin texto ({datos.get('status')})")
            return "".join(textos), uso.get("input_tokens"), uso.get("output_tokens")
        if "choices" not in datos:
            raise ErrorProveedor(f"{datos.get('code')} {str(datos.get('msg'))[:100]}")
        contenido = datos["choices"][0]["message"]["content"]
        return contenido, uso.get("prompt_tokens"), uso.get("completion_tokens")

    def _chat(self, cuerpo: dict) -> str:
        comprobar_tope()
        ruta, enviado = self._peticion(cuerpo)
        ultimo: Exception | None = None
        for intento in range(self._reintentos + 1):
            try:
                r = self._http.post(ruta, json=enviado)
                if r.status_code >= 500:
                    raise ErrorProveedor(f"HTTP {r.status_code}")
                r.raise_for_status()
                datos = r.json()
                if self._responses and "output" not in datos:
                    raise ErrorProveedor(f"{datos.get('code')} {str(datos.get('msg'))[:100]}")
                texto, entrada, salida = self._leer(datos, self._responses)
                registrar_uso(cuerpo["model"], entrada, salida)
                return texto
            except (httpx.TransportError, ErrorProveedor, ValueError) as e:
                ultimo = e
                if intento < self._reintentos:
                    time.sleep(self._pausa * (intento + 1))
        raise ErrorProveedor(f"{type(ultimo).__name__}: {ultimo}") from None

    def texto(self, prompt: str, modelo: str, max_tokens: int = 1024) -> str:
        return self._chat(
            {
                "model": modelo,
                "max_tokens": max_tokens,
                "messages": [{"role": "user", "content": prompt}],
            }
        )

    def estructurado(self, prompt: str, esquema: type[T], modelo: str, max_tokens: int = 2048) -> T:
        json_schema = esquema.model_json_schema()
        base = {"model": modelo, "max_tokens": max_tokens}
        if self._json_en_prompt:
            instruccion = (
                f"{prompt}\n\nResponde únicamente con un objeto JSON válido que cumpla este esquema, "
                f"sin texto extra ni bloques de código:\n{json.dumps(json_schema, ensure_ascii=False)}"
            )
            for _ in range(2):  # un reintento si el JSON viene roto
                contenido = self._chat(
                    {**base, "messages": [{"role": "user", "content": instruccion}]}
                )
                try:
                    return esquema.model_validate_json(_extraer_json(contenido))
                except ValidationError:
                    instruccion += "\n\nLa respuesta anterior no era un JSON válido para el esquema; corrígelo."
            raise RuntimeError("Respuesta sin estructura válida")
        try:
            contenido = self._chat(
                {
                    **base,
                    "messages": [{"role": "user", "content": prompt}],
                    "response_format": {
                        "type": "json_schema",
                        "json_schema": {"name": esquema.__name__, "schema": json_schema},
                    },
                }
            )
        except httpx.HTTPStatusError as e:
            if e.response.status_code not in (400, 422):
                raise
            # El proveedor no admite json_schema: se pide el JSON en el propio prompt.
            instruccion = (
                f"{prompt}\n\nResponde únicamente con un objeto JSON válido que cumpla este esquema:\n"
                f"{json.dumps(json_schema, ensure_ascii=False)}"
            )
            contenido = self._chat({**base, "messages": [{"role": "user", "content": instruccion}]})
        return esquema.model_validate_json(_extraer_json(contenido))


def _extraer_json(texto: str) -> str:
    """Quita vallas de código (```json ... ```) que algunos modelos añaden."""
    t = texto.strip()
    if t.startswith("```"):
        t = t.split("\n", 1)[1] if "\n" in t else t
        t = t.rsplit("```", 1)[0]
    return t.strip()


def crear_cliente(a: Settings | None = None) -> tuple[str, ClienteLLM]:
    """Devuelve (nombre del proveedor, cliente) según `LLM_PROVEEDOR`."""
    a = a or cargar()
    nombre, clave, url = proveedor_activo(a)
    if nombre == "claude_sdk":
        from fabrica.llm.claude_sdk import ClienteClaudeSDK

        return nombre, ClienteClaudeSDK()
    if not clave:
        raise ValueError(f"Falta la clave del proveedor '{nombre}' en ~/.config/mi-fabrica/env")
    if nombre == "openai_compat":
        if not url:
            raise ValueError("Falta OPENAI_COMPAT_BASE_URL en ~/.config/mi-fabrica/env")
        return nombre, ClienteOpenAICompat(clave, url)
    if nombre == "kie_gemini":
        return nombre, ClienteOpenAICompat(clave, url, json_en_prompt=True, reintentos=6)
    if nombre == "kie_gpt":
        return nombre, ClienteOpenAICompat(
            clave, url, json_en_prompt=True, reintentos=6, responses=True
        )
    return nombre, ClienteAnthropic(nombre, clave, url)
