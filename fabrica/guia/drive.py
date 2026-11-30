"""Google Drive por REST con una cuenta de servicio: sube el PDF y lo deja legible por enlace.

No usa el SDK de Google: firma el JWT de la cuenta de servicio con PyJWT, pide un token y llama a la API
v3 de Drive con httpx. La carpeta de destino debe estar compartida con el correo de la cuenta."""

import json
import time
from pathlib import Path

import httpx
import jwt

from fabrica.guia.almacen import (
    TIEMPO_ESPERA_S,
    AlmacenIncompleto,
    ErrorDeSubida,
    comprobar_nombre,
    exigir,
)
from fabrica.settings import Settings

AMBITO = "https://www.googleapis.com/auth/drive"
URL_TOKEN = "https://oauth2.googleapis.com/token"
URL_SUBIDA = "https://www.googleapis.com/upload/drive/v3/files"
URL_ARCHIVOS = "https://www.googleapis.com/drive/v3/files"
LIMITE = "fabrica-guia-limite"
CAMPOS_CUENTA = ("client_email", "private_key")


def cargar_cuenta(ruta: str) -> dict:
    """Lee el JSON de la cuenta de servicio; los errores nombran el fichero, nunca su contenido."""
    fichero = Path(ruta).expanduser()
    if not fichero.is_file():
        raise AlmacenIncompleto("DRIVE_CUENTA_SERVICIO apunta a un fichero que no existe")
    try:
        datos = json.loads(fichero.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise AlmacenIncompleto("DRIVE_CUENTA_SERVICIO no es un JSON legible") from None
    faltan = [c for c in CAMPOS_CUENTA if not isinstance(datos, dict) or not datos.get(c)]
    if faltan:
        raise AlmacenIncompleto(
            f"Al JSON de DRIVE_CUENTA_SERVICIO le faltan los campos: {', '.join(faltan)}"
        )
    return datos


def _json(respuesta: httpx.Response) -> dict:
    try:
        datos = respuesta.json()
    except ValueError:
        raise ErrorDeSubida(
            f"Google devolvió una respuesta no válida ({respuesta.status_code})"
        ) from None
    return datos if isinstance(datos, dict) else {}


class Drive:
    nombre = "drive"

    def __init__(self, cuenta: dict, carpeta_id: str, cliente: httpx.Client | None = None):
        self._cuenta = cuenta
        self._carpeta_id = carpeta_id
        self._cliente = cliente

    @classmethod
    def desde_ajustes(cls, a: Settings, cliente: httpx.Client | None = None) -> "Drive":
        exigir(
            "drive",
            DRIVE_CUENTA_SERVICIO=a.drive_cuenta_servicio,
            DRIVE_CARPETA_ID=a.drive_carpeta_id,
        )
        return cls(cargar_cuenta(a.drive_cuenta_servicio), a.drive_carpeta_id.strip(), cliente)

    def _token(self, cliente: httpx.Client) -> str:
        ahora = int(time.time())
        reclamo = {
            "iss": self._cuenta["client_email"],
            "scope": AMBITO,
            "aud": self._cuenta.get("token_uri") or URL_TOKEN,
            "iat": ahora,
            "exp": ahora + 3600,
        }
        try:
            firmado = jwt.encode(reclamo, self._cuenta["private_key"], algorithm="RS256")
        except Exception:  # noqa: BLE001 - la clave privada no debe aparecer en ningún mensaje
            raise ErrorDeSubida("La clave privada de la cuenta de servicio no es válida") from None
        respuesta = cliente.post(
            reclamo["aud"],
            data={
                "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
                "assertion": firmado,
            },
        )
        token = _json(respuesta).get("access_token") if respuesta.status_code == 200 else None
        if not token:
            raise ErrorDeSubida(f"Google rechazó la cuenta de servicio ({respuesta.status_code})")
        return token

    def _existente(self, cliente: httpx.Client, cabeceras: dict, nombre: str) -> str | None:
        """Id de un fichero ya subido con ese nombre en la carpeta (reintentos sin duplicar)."""
        consulta = f"name='{nombre}' and '{self._carpeta_id}' in parents and trashed=false"
        respuesta = cliente.get(
            URL_ARCHIVOS,
            params={
                "q": consulta,
                "fields": "files(id)",
                "supportsAllDrives": "true",
                "includeItemsFromAllDrives": "true",
            },
            headers=cabeceras,
        )
        if not 200 <= respuesta.status_code < 300:
            raise ErrorDeSubida(f"Drive respondió {respuesta.status_code} al buscar la guía")
        archivos = _json(respuesta).get("files") or []
        return archivos[0].get("id") if archivos and isinstance(archivos[0], dict) else None

    def _subir_fichero(
        self, cliente: httpx.Client, cabeceras: dict, pdf: bytes, nombre: str
    ) -> str:
        metadatos = json.dumps({"name": nombre, "parents": [self._carpeta_id]})
        cuerpo = (
            (
                f"--{LIMITE}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n{metadatos}\r\n"
                f"--{LIMITE}\r\nContent-Type: application/pdf\r\n\r\n"
            ).encode()
            + pdf
            + f"\r\n--{LIMITE}--".encode()
        )
        respuesta = cliente.post(
            URL_SUBIDA,
            params={"uploadType": "multipart", "supportsAllDrives": "true", "fields": "id"},
            headers={**cabeceras, "Content-Type": f"multipart/related; boundary={LIMITE}"},
            content=cuerpo,
        )
        if not 200 <= respuesta.status_code < 300:
            raise ErrorDeSubida(f"Drive respondió {respuesta.status_code} al subir la guía")
        identificador = _json(respuesta).get("id")
        if not identificador:
            raise ErrorDeSubida("Drive no devolvió el identificador del fichero")
        return identificador

    def _borrar(self, cliente: httpx.Client, cabeceras: dict, identificador: str) -> None:
        try:
            cliente.delete(
                f"{URL_ARCHIVOS}/{identificador}",
                params={"supportsAllDrives": "true"},
                headers=cabeceras,
            )
        except httpx.HTTPError:
            pass  # best effort: el error que se informa es el del permiso

    def subir(self, pdf_path: Path, nombre: str) -> str:
        comprobar_nombre(nombre)
        pdf = pdf_path.read_bytes()
        cliente = self._cliente or httpx.Client(timeout=TIEMPO_ESPERA_S)
        try:
            cabeceras = {"Authorization": f"Bearer {self._token(cliente)}"}
            previo = self._existente(cliente, cabeceras, nombre)
            identificador = previo or self._subir_fichero(cliente, cabeceras, pdf, nombre)
            permiso = cliente.post(
                f"{URL_ARCHIVOS}/{identificador}/permissions",
                params={"supportsAllDrives": "true"},
                headers=cabeceras,
                json={"role": "reader", "type": "anyone"},
            )
            if not 200 <= permiso.status_code < 300:
                if not previo:
                    self._borrar(cliente, cabeceras, identificador)
                raise ErrorDeSubida(
                    f"Drive no dejó la guía pública por enlace ({permiso.status_code})"
                )
        except httpx.HTTPError as e:
            raise ErrorDeSubida(f"Google no respondió ({type(e).__name__})") from None
        finally:
            if self._cliente is None:
                cliente.close()
        return f"https://drive.google.com/file/d/{identificador}/view"

    def borrar(self, nombre: str) -> None:
        comprobar_nombre(nombre)
        cliente = self._cliente or httpx.Client(timeout=TIEMPO_ESPERA_S)
        try:
            cabeceras = {"Authorization": f"Bearer {self._token(cliente)}"}
            identificador = self._existente(cliente, cabeceras, nombre)
            if identificador is None:
                return
            respuesta = cliente.delete(
                f"{URL_ARCHIVOS}/{identificador}",
                params={"supportsAllDrives": "true"},
                headers=cabeceras,
            )
            if not 200 <= respuesta.status_code < 300:
                raise ErrorDeSubida(f"Drive respondió {respuesta.status_code} al borrar el fichero")
        except httpx.HTTPError as e:
            raise ErrorDeSubida(f"Google no respondió ({type(e).__name__})") from None
        finally:
            if self._cliente is None:
                cliente.close()
