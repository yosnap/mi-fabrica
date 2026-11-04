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


class ErrorTelegram(RuntimeError):
    pass


def datos_callback(decision: str, run_id: str) -> str:
    return f"{PREFIJO}:{decision}:{run_id}"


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

    def enviar_album(self, fotos: list[Path]) -> None:
        """Envía hasta 10 imágenes como un álbum, en el orden dado."""
        if not 2 <= len(fotos) <= 10:
            raise ErrorTelegram("enviar_album: Telegram admite entre 2 y 10 imágenes por álbum")
        media = [{"type": "photo", "media": f"attach://foto{i}"} for i in range(len(fotos))]
        archivos = {f"foto{i}": (f.name, f.read_bytes(), "image/png") for i, f in enumerate(fotos)}
        try:
            r = self._http.post(
                f"{self._base}/sendMediaGroup",
                data={"chat_id": str(self._chat_id), "media": json.dumps(media)},
                files=archivos,
            )
            cuerpo = r.json()
        except (httpx.HTTPError, ValueError) as e:
            raise ErrorTelegram(f"sendMediaGroup: {type(e).__name__}") from None
        if not cuerpo.get("ok"):
            raise ErrorTelegram(f"sendMediaGroup: {cuerpo.get('description', r.status_code)}")

    def enviar_documento(self, ruta: Path, texto: str = "") -> None:
        """Envía un fichero (por ejemplo, un PDF) con un texto opcional."""
        try:
            r = self._http.post(
                f"{self._base}/sendDocument",
                data={"chat_id": str(self._chat_id), "caption": texto[:1000]},
                files={"document": (ruta.name, ruta.read_bytes())},
            )
            cuerpo = r.json()
        except (httpx.HTTPError, ValueError) as e:
            raise ErrorTelegram(f"sendDocument: {type(e).__name__}") from None
        if not cuerpo.get("ok"):
            raise ErrorTelegram(f"sendDocument: {cuerpo.get('description', r.status_code)}")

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

    def escuchar(self, al_decidir: Callable[[str, str, str], None], parar: threading.Event) -> None:
        """Bucle de sondeo largo. al_decidir(run_id, decision, nombre) reenvía la decisión al flujo."""
        offset = None
        while not parar.is_set():
            try:
                novedades = self._llamar(
                    "getUpdates", offset=offset, timeout=50, allowed_updates=["callback_query"]
                )
            except ErrorTelegram as e:
                log.warning("Telegram no responde (%s); reintento en 5 s", e)
                parar.wait(5)
                continue
            for u in novedades:
                offset = u["update_id"] + 1
                self._procesar(u.get("callback_query"), al_decidir)

    def _procesar(self, cb: dict | None, al_decidir: Callable[[str, str, str], None]) -> None:
        if not cb:
            return
        origen = cb.get("from", {}).get("id")
        chat = cb.get("message", {}).get("chat", {}).get("id")
        if self._chat_id is None or origen != self._chat_id or chat != self._chat_id:
            log.warning("Clic de un usuario no autorizado (id %s); ignorado", origen)
            self._responder(cb["id"], "No autorizado")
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

    def _responder(self, callback_id: str, texto: str) -> None:
        try:
            self._llamar("answerCallbackQuery", callback_query_id=callback_id, text=texto)
        except ErrorTelegram as e:
            log.warning("No se pudo responder al clic: %s", e)
