"""Bot de Telegram: envía el paquete a revisar y recoge el clic de aprobación.

Usa la API HTTP directamente con httpx. Los errores nunca incluyen la URL, porque lleva el token.
"""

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


class ErrorTelegram(RuntimeError):
    pass


def datos_callback(decision: str, run_id: str) -> str:
    return f"{PREFIJO}:{decision}:{run_id}"


def datos_competidor(decision: str, competidor_id: int) -> str:
    return f"{PREFIJO_COMPETIDOR}:{decision}:{competidor_id}"


def leer_competidor(datos: str) -> tuple[int, str] | None:
    """Devuelve (competidor_id, decision) o None si no es un botón de competidores."""
    partes = datos.split(":", 2)
    if (
        len(partes) != 3
        or partes[0] != PREFIJO_COMPETIDOR
        or partes[1] not in DECISIONES_COMPETIDOR
        or not partes[2].isdigit()
    ):
        return None
    return int(partes[2]), partes[1]


def leer_callback(datos: str) -> tuple[str, str] | None:
    """Devuelve (run_id, decision) o None si no es un botón de la fábrica."""
    partes = datos.split(":", 2)
    if len(partes) != 3 or partes[0] != PREFIJO or partes[1] not in DECISIONES:
        return None
    return partes[2], partes[1]


class Telegram:
    def __init__(self, token: str, chat_id: int | None, cliente: httpx.Client | None = None):
        self._base = f"{API}/bot{token}"
        self._chat_id = chat_id
        self._http = cliente or httpx.Client(timeout=70)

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

    def enviar_competidor(self, competidor_id: int, texto: str) -> None:
        """Propone un competidor con los botones para vigilarlo o descartarlo."""
        botones = [
            [{"text": "✅ Vigilar", "callback_data": datos_competidor("aprobado", competidor_id)}],
            [
                {
                    "text": "❌ Descartar",
                    "callback_data": datos_competidor("descartado", competidor_id),
                }
            ],
        ]
        self._llamar(
            "sendMessage",
            chat_id=self._chat_id,
            text=texto[:4000],
            reply_markup={"inline_keyboard": botones},
            disable_web_page_preview=True,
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
    ) -> None:
        """Bucle de sondeo largo. al_decidir(run_id, decision, nombre) reenvía la decisión al flujo.

        al_competidor(competidor_id, decision) registra si se vigila o no a un competidor propuesto.
        """
        offset = None
        while not parar.is_set():
            try:
                novedades = self._llamar(
                    "getUpdates", offset=offset, timeout=50, allowed_updates=["callback_query"]
                )
                for u in novedades:
                    offset = u["update_id"] + 1
                    self._procesar(u.get("callback_query"), al_decidir, al_competidor)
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
            self._procesar_competidor(cb, chat, competidor, al_competidor)
            return
        leido = leer_callback(cb.get("data", ""))
        if leido is None:
            return
        run_id, decision = leido
        nombre = cb["from"].get("first_name", "tú")
        try:
            al_decidir(run_id, decision, nombre)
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

    def _procesar_competidor(
        self,
        cb: dict,
        chat: int,
        leido: tuple[int, str],
        al_competidor: Callable[[int, str], bool] | None,
    ) -> None:
        competidor_id, decision = leido
        try:
            registrado = al_competidor(competidor_id, decision) if al_competidor else False
        except Exception:
            log.exception("No se pudo registrar la decisión sobre el competidor %s", competidor_id)
            self._responder(cb["id"], "Error al registrar la decisión")
            return
        if al_competidor is None:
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
                text=f"{cb['message'].get('text', '')}\n\n{RESUMEN_COMPETIDOR[decision]} ({nombre})",
            )
        except ErrorTelegram as e:
            log.warning("No se pudo actualizar el mensaje: %s", e)

    def _responder(self, callback_id: str, texto: str) -> None:
        try:
            self._llamar("answerCallbackQuery", callback_query_id=callback_id, text=texto)
        except ErrorTelegram as e:
            log.warning("No se pudo responder al clic: %s", e)
