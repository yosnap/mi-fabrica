"""Contraseña y sesión del panel.

Una sola persona usa el panel: la contraseña la escribe Paulo en la terminal (`fabrica panel-clave`) y se
guarda solo como resumen scrypt con sal, en un fichero que solo lee su usuario. La sesión es una cookie
firmada con un secreto que cambia cada vez que se cambia la contraseña, así que cambiarla cierra todas
las sesiones abiertas.
"""

import base64
import hashlib
import hmac
import json
import os
import secrets
import threading
import time
import unicodedata
from collections.abc import Callable
from pathlib import Path

from fabrica.settings import FICHERO_USUARIO

FICHERO_ACCESO = FICHERO_USUARIO.parent / "panel-acceso.json"
EXIGIR_POR_DEFECTO = True
COOKIE = "panel_sesion"
MIN_CLAVE = 12
MAX_CLAVE = 200
DURACION_SESION_S = 8 * 3600
INTENTOS = 5
VENTANA_S = 300
BLOQUEO_S = 300
SCRYPT = {"n": 2**14, "r": 8, "p": 1, "maxmem": 64 * 1024 * 1024, "dklen": 32}


class ClaveInvalida(ValueError):
    """La contraseña no cumple los mínimos."""


def _resumen(clave: str, sal: bytes) -> bytes:
    # NFC: la misma contraseña tecleada con otro teclado o sistema (é como una letra o como e + tilde)
    # tiene que dar el mismo resumen.
    normalizada = unicodedata.normalize("NFC", clave)
    return hashlib.scrypt(normalizada.encode("utf-8"), salt=sal, **SCRYPT)


def guardar_clave(clave: str, fichero: Path | None = None) -> None:
    """Guarda el resumen de la contraseña y un secreto nuevo para firmar sesiones."""
    if len(clave) < MIN_CLAVE:
        raise ClaveInvalida(f"La contraseña necesita al menos {MIN_CLAVE} caracteres.")
    if len(clave) > MAX_CLAVE:
        raise ClaveInvalida(f"La contraseña no puede pasar de {MAX_CLAVE} caracteres.")
    destino = fichero or FICHERO_ACCESO
    sal = secrets.token_bytes(16)
    datos = {
        "version": 1,
        "sal": sal.hex(),
        "resumen": _resumen(clave, sal).hex(),
        "secreto": secrets.token_hex(32),
        "creada": int(time.time()),
    }
    destino.parent.mkdir(parents=True, exist_ok=True)
    temporal = destino.with_suffix(".tmp")
    # El fichero nace con permisos 0600: nunca existe una versión legible por otros.
    descriptor = os.open(temporal, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as f:
        json.dump(datos, f)
    os.replace(temporal, destino)


def _leer(fichero: Path | None = None) -> dict | None:
    try:
        datos = json.loads((fichero or FICHERO_ACCESO).read_text(encoding="utf-8"))
        bytes.fromhex(datos["sal"])
        bytes.fromhex(datos["resumen"])
        bytes.fromhex(datos["secreto"])
        return datos
    except (OSError, ValueError, KeyError, TypeError):
        return None


class Limitador:
    """Reserva cada intento ANTES de comprobarlo: pasados unos cuantos en la ventana, el resto se rechaza
    sin llegar a comprobar nada, aunque lleguen todos a la vez. Una sola persona usa el panel."""

    def __init__(self, reloj: Callable[[], float] = time.monotonic) -> None:
        self._reloj = reloj
        self._cerrojo = threading.Lock()
        self._intentos: list[float] = []
        self._bloqueado_hasta = 0.0

    def bloqueado(self) -> bool:
        return self._reloj() < self._bloqueado_hasta

    def reservar(self) -> bool:
        """True si este intento puede seguir adelante. Cuenta como gastado aunque luego acierte o falle."""
        with self._cerrojo:
            ahora = self._reloj()
            if ahora < self._bloqueado_hasta:
                return False
            self._intentos = [t for t in self._intentos if ahora - t < VENTANA_S]
            if len(self._intentos) >= INTENTOS:
                self._bloqueado_hasta = ahora + BLOQUEO_S
                self._intentos = []
                return False
            self._intentos.append(ahora)
            return True

    def acierto(self) -> None:
        with self._cerrojo:
            self._intentos = []


class Acceso:
    def __init__(
        self,
        exigido: bool | None = None,
        fichero: Path | None = None,
        reloj: Callable[[], float] = time.time,
    ) -> None:
        self.exigido = EXIGIR_POR_DEFECTO if exigido is None else exigido
        self._fichero = fichero
        self._reloj = reloj
        self.limitador = Limitador()

    def hay_clave(self) -> bool:
        return _leer(self._fichero) is not None

    def verificar(self, clave: str) -> bool:
        """Comprueba la contraseña en tiempo constante. Sin contraseña guardada nunca entra nadie."""
        datos = _leer(self._fichero)
        if datos is None or not clave or len(clave) > MAX_CLAVE:
            return False
        esperado = bytes.fromhex(datos["resumen"])
        return hmac.compare_digest(_resumen(clave, bytes.fromhex(datos["sal"])), esperado)

    def _firma(self, cuerpo: bytes, secreto: str) -> str:
        return hmac.new(bytes.fromhex(secreto), cuerpo, hashlib.sha256).hexdigest()

    def emitir_sesion(self) -> str:
        datos = _leer(self._fichero)
        if datos is None:
            raise RuntimeError("No hay contraseña configurada")
        cuerpo = json.dumps(
            {"exp": int(self._reloj()) + DURACION_SESION_S, "n": secrets.token_hex(8)}
        )
        # Se firma el texto tal como viaja en la cookie: cambiarle una sola letra lo invalida.
        parte = base64.urlsafe_b64encode(cuerpo.encode()).decode()
        return f"{parte}.{self._firma(parte.encode(), datos['secreto'])}"

    def sesion_valida(self, token: str | None) -> bool:
        datos = _leer(self._fichero)
        if not token or datos is None or token.count(".") != 1 or len(token) > 400:
            return False
        parte, firma = token.split(".")
        esperada = self._firma(parte.encode(), datos["secreto"])
        # En bytes: `compare_digest` con texto no ASCII lanzaría una excepción en vez de decir que no.
        if not hmac.compare_digest(firma.encode("utf-8"), esperada.encode()):
            return False
        try:
            caduca = json.loads(base64.urlsafe_b64decode(parte.encode()))["exp"]
        except (ValueError, KeyError, TypeError):
            return False
        return isinstance(caduca, int) and self._reloj() < caduca

    def entra(self, request_cookies: dict[str, str]) -> bool:
        """¿Puede esta petición ver el panel?"""
        return (not self.exigido) or self.sesion_valida(request_cookies.get(COOKIE))
