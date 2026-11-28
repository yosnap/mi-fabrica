"""Bot de Telegram: envía el paquete a revisar y recoge el clic de aprobación.

Usa la API HTTP directamente con httpx. Los errores nunca incluyen la URL, porque lleva el token.
"""

import hashlib
import json
import logging
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx

from fabrica.orquestacion.eventos import DECISIONES

API = "https://api.telegram.org"
PREFIJO = "ap"
PREFIJO_COMPETIDOR = "cp"  # botones de aprobación de competidores propuestos
DECISIONES_COMPETIDOR = ("aprobado", "descartado")
PREFIJO_IDEA = "id"  # botones de las ideas propuestas
DECISIONES_IDEA = ("guardada", "descartada")
VIDEO_MAX_BYTES = 50 * 1024 * 1024  # límite de Telegram para vídeos enviados por un bot
ALBUM_MAX = 10  # imágenes por álbum que admite Telegram
log = logging.getLogger("fabrica.telegram")

ROTULOS = {
    "aprobado": "✅ Aprobar",
    "aprobado_sin_video": "✅ Aprobar sin vídeo",
    "rechazado": "❌ Rechazar",
}
RESUMEN = {
    "aprobado": "Aprobado",
    "aprobado_sin_video": "Aprobado sin vídeo",
    "rechazado": "Rechazado",
}


RESUMEN_COMPETIDOR = {"aprobado": "Se vigilará", "descartado": "Descartado"}
RESUMEN_IDEA = {"guardada": "Guardada", "descartada": "Descartada"}


# Última vez que cada bot completó un sondeo (reloj monotónico del proceso). El panel corre en el mismo
# proceso que la escucha y lo lee para saber si el bot está vivo; la clave es un resumen del token, no el token.
_LATIDOS: dict[str, float] = {}


class ErrorTelegram(RuntimeError):
    pass


class DecisionAjena(Exception):
    """El botón es de otro perfil: no se reenvía ni se decide."""


RESPUESTA_AJENA = "Este botón es de otro perfil"


# Letra por decisión: con perfiles de 32 caracteres el `callback_data` solo cabe en 64 bytes así.
CODIGOS_DECISION = {"aprobado": "a", "rechazado": "r", "aprobado_sin_video": "v"}
DECISION_DE_CODIGO = {c: d for d, c in CODIGOS_DECISION.items()}


def datos_callback(decision: str, run_id: str) -> str:
    return f"{PREFIJO}:{CODIGOS_DECISION[decision]}:{run_id}"


def datos_competidor(decision: str, competidor_id: int) -> str:
    return f"{PREFIJO_COMPETIDOR}:{decision}:{competidor_id}"


def _leer_boton(prefijo: str, decisiones: tuple[str, ...], datos: str) -> tuple[int, str] | None:
    """Devuelve (id, decision) si `datos` es un botón de ese prefijo y decisión conocida."""
    partes = datos.split(":", 2)
    if (
        len(partes) != 3
        or partes[0] != prefijo
        or partes[1] not in decisiones
        or not (partes[2].isascii() and partes[2].isdecimal())
    ):
        return None
    return int(partes[2]), partes[1]


def leer_competidor(datos: str) -> tuple[int, str] | None:
    """Devuelve (competidor_id, decision) o None si no es un botón de competidores."""
    return _leer_boton(PREFIJO_COMPETIDOR, DECISIONES_COMPETIDOR, datos)


def datos_idea(decision: str, idea_id: int) -> str:
    return f"{PREFIJO_IDEA}:{decision}:{idea_id}"


def leer_idea(datos: str) -> tuple[int, str] | None:
    """Devuelve (idea_id, decision) o None si no es un botón de ideas."""
    return _leer_boton(PREFIJO_IDEA, DECISIONES_IDEA, datos)


def leer_callback(datos: str) -> tuple[str, str] | None:
    """Devuelve (run_id, decision) o None si no es un botón de la fábrica."""
    partes = datos.split(":", 2)
    if len(partes) != 3 or partes[0] != PREFIJO:
        return None
    # El nombre completo es el formato de los botones enviados antes de los códigos cortos.
    decision = DECISION_DE_CODIGO.get(partes[1], partes[1])
    if decision not in DECISIONES:
        return None
    return partes[2], decision


class Telegram:
    def __init__(self, token: str, chat_id: int | None, cliente: httpx.Client | None = None):
        self._base = f"{API}/bot{token}"
        self._clave_latido = hashlib.sha256(token.encode()).hexdigest()[:16]
        self._chat_id = chat_id
        self._http = cliente or httpx.Client(timeout=70)

    def segundos_desde_latido(self) -> float | None:
        """Segundos desde que este bot completó un sondeo; None si no ha escuchado en este proceso."""
        anotado = _LATIDOS.get(self._clave_latido)
        return None if anotado is None else max(time.monotonic() - anotado, 0.0)

    def _llamar(self, metodo: str, **datos: Any) -> Any:
        try:
            r = self._http.post(f"{self._base}/{metodo}", json=datos)
            cuerpo = r.json()
        except (httpx.HTTPError, ValueError) as e:
            raise ErrorTelegram(f"{metodo}: {type(e).__name__}") from None
        if not cuerpo.get("ok"):
            raise ErrorTelegram(f"{metodo}: {cuerpo.get('description', r.status_code)}")
        return cuerpo["result"]

    def _multipart(self, metodo: str, data: dict[str, str], files: dict) -> None:
        try:
            r = self._http.post(f"{self._base}/{metodo}", data=data, files=files)
            cuerpo = r.json()
        except (httpx.HTTPError, ValueError) as e:
            raise ErrorTelegram(f"{metodo}: {type(e).__name__}") from None
        if not cuerpo.get("ok"):
            raise ErrorTelegram(f"{metodo}: {cuerpo.get('description', r.status_code)}")

    def enviar_album(self, fotos: list[Path]) -> None:
        """Envía imágenes en orden: una sola como foto, hasta 10 como álbum y más en varios álbumes."""
        if not fotos:
            return
        if len(fotos) == 1:
            self._multipart(
                "sendPhoto",
                {"chat_id": str(self._chat_id)},
                {"photo": (fotos[0].name, fotos[0].read_bytes(), "image/png")},
            )
            return
        tandas = -(
            -len(fotos) // ALBUM_MAX
        )  # reparto parejo: nunca queda una tanda de una sola foto
        tamano = -(-len(fotos) // tandas)
        for i in range(0, len(fotos), tamano):
            grupo = fotos[i : i + tamano]
            media = [{"type": "photo", "media": f"attach://foto{n}"} for n in range(len(grupo))]
            archivos = {
                f"foto{n}": (f.name, f.read_bytes(), "image/png") for n, f in enumerate(grupo)
            }
            self._multipart(
                "sendMediaGroup",
                {"chat_id": str(self._chat_id), "media": json.dumps(media)},
                archivos,
            )

    def enviar_documento(self, ruta: Path, texto: str = "") -> None:
        """Envía un fichero (por ejemplo, un PDF) con un texto opcional."""
        self._multipart(
            "sendDocument",
            {"chat_id": str(self._chat_id), "caption": texto[:1000]},
            {"document": (ruta.name, ruta.read_bytes())},
        )

    def enviar_video(self, ruta: Path, texto: str = "") -> None:
        """Envía un vídeo reproducible en el propio chat. Falla si supera el límite de Telegram."""
        tamano = ruta.stat().st_size
        if tamano > VIDEO_MAX_BYTES:
            raise ErrorTelegram(
                f"sendVideo: el vídeo pesa {tamano / 1_048_576:.1f} MB y el límite es 50 MB"
            )
        self._multipart(
            "sendVideo",
            {
                "chat_id": str(self._chat_id),
                "caption": texto[:1000],
                "supports_streaming": "true",
            },
            {"video": (ruta.name, ruta.read_bytes(), "video/mp4")},
        )

    def enviar_aprobacion(self, run_id: str, texto: str, con_video: bool = False) -> int:
        decisiones = ["aprobado", "rechazado"] if not con_video else list(DECISIONES)
        botones = [
            [{"text": ROTULOS[d], "callback_data": datos_callback(d, run_id)}] for d in decisiones
        ]
        r = self._llamar(
            "sendMessage",
            chat_id=self._chat_id,
            text=texto,
            reply_markup={"inline_keyboard": botones},
        )
        return int(r["message_id"])

    def _enviar_decidible(self, texto: str, botones: list[tuple[str, str]]) -> None:
        """Mensaje con un botón por fila: (etiqueta, callback_data)."""
        self._llamar(
            "sendMessage",
            chat_id=self._chat_id,
            text=texto[:4000],
            reply_markup={
                "inline_keyboard": [[{"text": t, "callback_data": d}] for t, d in botones]
            },
            disable_web_page_preview=True,
        )

    def enviar_competidor(self, competidor_id: int, texto: str) -> None:
        """Propone un competidor con los botones para vigilarlo o descartarlo."""
        self._enviar_decidible(
            texto,
            [
                ("✅ Vigilar", datos_competidor("aprobado", competidor_id)),
                ("❌ Descartar", datos_competidor("descartado", competidor_id)),
            ],
        )

    def enviar_idea(self, idea_id: int, texto: str) -> None:
        """Propone una idea con los botones para guardarla o descartarla."""
        self._enviar_decidible(
            texto,
            [
                ("✅ Guardar", datos_idea("guardada", idea_id)),
                ("❌ Descartar", datos_idea("descartada", idea_id)),
            ],
        )

    def enviar_texto(self, texto: str) -> None:
        self._llamar("sendMessage", chat_id=self._chat_id, text=texto)

    def vincular(self, segundos: int = 120) -> tuple[int, str]:
        """Espera el primer mensaje que reciba el bot y devuelve (chat_id, nombre)."""
        fin = time.monotonic() + segundos
        offset = None
        while time.monotonic() < fin:
            for u in self._llamar(
                "getUpdates", offset=offset, timeout=20, allowed_updates=["message"]
            ):
                offset = u["update_id"] + 1
                m = u.get("message")
                if m:
                    return int(m["chat"]["id"]), m["from"].get("first_name", "")
        raise ErrorTelegram("vincular: no llegó ningún mensaje al bot")

    def escuchar(
        self,
        al_decidir: Callable[[str, str, str], None],
        parar: threading.Event,
        al_competidor: Callable[[int, str], bool] | None = None,
        al_idea: Callable[[int, str], bool] | None = None,
        al_texto: Callable[[str, str], str | None] | None = None,
    ) -> None:
        """Bucle de sondeo largo. al_decidir(run_id, decision, nombre) reenvía la decisión al flujo.

        al_competidor(competidor_id, decision) registra si se vigila o no a un competidor propuesto.
        al_idea(idea_id, decision) registra si se guarda o se descarta una idea propuesta.
        al_texto(texto, citado) recibe las respuestas de texto del chat autorizado a un mensaje del
        bot (p. ej. el motivo de un rechazo), con el texto del mensaje citado, y devuelve, si
        procede, la respuesta que se le envía.
        """
        offset = None
        while not parar.is_set():
            try:
                novedades = self._llamar(
                    "getUpdates",
                    offset=offset,
                    timeout=50,
                    allowed_updates=["callback_query", "message"],
                )
                _LATIDOS[self._clave_latido] = time.monotonic()
                for u in novedades:
                    offset = u["update_id"] + 1
                    self._procesar(u.get("callback_query"), al_decidir, al_competidor, al_idea)
                    self._procesar_texto(u.get("message"), al_texto)
            except ErrorTelegram as e:
                log.warning("Telegram no responde (%s); reintento en 5 s", e)
                parar.wait(5)
            except Exception:  # una respuesta inesperada no debe matar el hilo del bot
                log.exception("Fallo inesperado al escuchar Telegram; reintento en 5 s")
                parar.wait(5)

    def _procesar(
        self,
        cb: dict | None,
        al_decidir: Callable[[str, str, str], None],
        al_competidor: Callable[[int, str], bool] | None = None,
        al_idea: Callable[[int, str], bool] | None = None,
    ) -> None:
        if not cb:
            return
        origen = cb.get("from", {}).get("id")
        chat = cb.get("message", {}).get("chat", {}).get("id")
        if self._chat_id is None or origen != self._chat_id or chat != self._chat_id:
            log.warning("Clic de un usuario no autorizado (id %s); ignorado", origen)
            self._responder(cb["id"], "No autorizado")
            return
        competidor = leer_competidor(cb.get("data", ""))
        if competidor is not None:
            self._procesar_elemento(cb, chat, competidor, al_competidor, RESUMEN_COMPETIDOR)
            return
        idea = leer_idea(cb.get("data", ""))
        if idea is not None:
            self._procesar_elemento(cb, chat, idea, al_idea, RESUMEN_IDEA)
            return
        leido = leer_callback(cb.get("data", ""))
        if leido is None:
            return
        run_id, decision = leido
        nombre = cb["from"].get("first_name", "tú")
        try:
            al_decidir(run_id, decision, nombre)
        except DecisionAjena:
            self._responder(cb["id"], RESPUESTA_AJENA)
            return
        except Exception:
            log.exception("No se pudo reenviar la decisión de %s", run_id)
            self._responder(cb["id"], "Error al registrar la decisión")
            return
        self._responder(cb["id"], "Registrado")
        try:
            self._llamar(
                "editMessageText",
                chat_id=chat,
                message_id=cb["message"]["message_id"],
                text=f"{cb['message'].get('text', run_id)}\n\n{RESUMEN[decision]} por {nombre}",
            )
        except ErrorTelegram as e:
            log.warning("No se pudo actualizar el mensaje: %s", e)

    def _procesar_texto(
        self, msg: dict | None, manejador: Callable[[str, str], str | None] | None
    ) -> None:
        """Mensaje de texto libre del chat autorizado; los comandos («/...») y los demás se ignoran."""
        if not msg or manejador is None or self._chat_id is None:
            return
        texto = (msg.get("text") or "").strip()
        reply = msg.get("reply_to_message") or {}
        citado = (reply.get("text") or "") if reply.get("from", {}).get("is_bot") else ""
        if (
            msg.get("from", {}).get("id") != self._chat_id
            or msg.get("chat", {}).get("id") != self._chat_id
            or not texto
            or texto.startswith("/")
            or not citado
        ):
            return
        try:
            respuesta = manejador(texto[:500], citado)
        except Exception:
            log.exception("No se pudo procesar el mensaje de texto")
            return
        if respuesta:
            try:
                self.enviar_texto(respuesta)
            except ErrorTelegram as e:
                log.warning("No se pudo responder al mensaje: %s", e)

    def _procesar_elemento(
        self,
        cb: dict,
        chat: int,
        leido: tuple[int, str],
        manejador: Callable[[int, str], bool] | None,
        resumen: dict[str, str],
    ) -> None:
        """Clic en un botón de competidor o de idea: registra la decisión y marca el mensaje."""
        elemento_id, decision = leido
        try:
            registrado = manejador(elemento_id, decision) if manejador else False
        except DecisionAjena:
            self._responder(cb["id"], RESPUESTA_AJENA)
            return
        except Exception:
            log.exception("No se pudo registrar la decisión %s sobre %s", decision, elemento_id)
            self._responder(cb["id"], "Error al registrar la decisión")
            return
        if manejador is None:
            self._responder(cb["id"], "No disponible ahora")
            return
        self._responder(cb["id"], "Registrado" if registrado else "Ya estaba decidido")
        if not registrado:
            return
        nombre = cb["from"].get("first_name", "tú")
        try:
            self._llamar(
                "editMessageText",
                chat_id=chat,
                message_id=cb["message"]["message_id"],
                text=f"{cb['message'].get('text', '')[:3800]}\n\n{resumen[decision]} ({nombre})",
            )
        except ErrorTelegram as e:
            log.warning("No se pudo actualizar el mensaje: %s", e)

    def _responder(self, callback_id: str, texto: str) -> None:
        try:
            self._llamar("answerCallbackQuery", callback_query_id=callback_id, text=texto)
        except ErrorTelegram as e:
            log.warning("No se pudo responder al clic: %s", e)
