"""Cliente de la API de SocialBu (https://socialbu.com/api/v1): cuentas, subida de medios y posts.

Autentica con el token de Settings -> API for Developers. Los errores nunca incluyen el token.
"""

import mimetypes
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

BASE = "https://socialbu.com/api/v1"
ESPERA_SUBIDA = 40  # segundos máximos esperando a que SocialBu procese un fichero subido


class ErrorSocialBu(RuntimeError):
    pass


class ErrorIncierto(ErrorSocialBu):
    """La petición pudo llegar a SocialBu y no se sabe si surtió efecto (corte, timeout, cuerpo ilegible)."""


def _mensaje(r: httpx.Response) -> str:
    try:
        cuerpo = r.json()
        return str(cuerpo.get("message") or cuerpo)[:300]
    except ValueError:
        return r.text[:300]


class SocialBu:
    def __init__(self, token: str, transporte: httpx.BaseTransport | None = None) -> None:
        if not token:
            raise ErrorSocialBu("Falta SOCIALBU_API_KEY en ~/.config/mi-fabrica/env")
        self._http = httpx.Client(
            base_url=BASE,
            headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
            timeout=60,
            transport=transporte,
        )
        self._transporte = transporte

    def _llamar(self, metodo: str, ruta: str, **kw: Any) -> Any:
        try:
            r = self._http.request(metodo, ruta, **kw)
        except (httpx.ConnectError, httpx.ConnectTimeout) as e:  # no llegó a salir
            raise ErrorSocialBu(f"{metodo} {ruta}: {type(e).__name__}") from None
        except httpx.HTTPError as e:
            raise ErrorIncierto(f"{metodo} {ruta}: {type(e).__name__}") from None
        if r.status_code >= 400:
            raise ErrorSocialBu(f"{metodo} {ruta}: {r.status_code} {_mensaje(r)}")
        try:
            return r.json() if r.content else {}
        except ValueError:
            raise ErrorIncierto(
                f"{metodo} {ruta}: {r.status_code} con cuerpo que no es JSON"
            ) from None

    def cuentas(self) -> list[dict]:
        return self._llamar("GET", "/accounts")

    def resolver_cuentas(self, deseadas: list[tuple[str, str]]) -> dict[tuple[str, str], int]:
        """Id de cada cuenta pedida como (tipo, nombre). Falla si alguna no está conectada y activa."""
        por_clave = {(c["type"], c["name"]): c["id"] for c in self.cuentas() if c.get("active")}
        faltan = [d for d in deseadas if d not in por_clave]
        if faltan:
            raise ErrorSocialBu(f"Cuentas no conectadas o inactivas en SocialBu: {faltan}")
        return {d: por_clave[d] for d in deseadas}

    def subir(self, ruta: Path) -> str:
        """Sube un fichero a SocialBu y devuelve su `upload_token`."""
        mime = mimetypes.guess_type(ruta.name)[0] or "application/octet-stream"
        permiso = self._llamar("POST", "/upload_media", json={"name": ruta.name, "mime_type": mime})
        try:
            # La URL firmada es de otro servidor: no lleva la cabecera de autorización.
            r = httpx.Client(transport=self._transporte, timeout=120).put(
                permiso["signed_url"],
                content=ruta.read_bytes(),
                # Las cabeceras que exige SocialBu para la URL firmada (Content-Length lo pone httpx).
                headers={"Content-Type": mime, "x-amz-acl": "private"},
            )
        except httpx.HTTPError as e:
            raise ErrorSocialBu(f"subida de {ruta.name}: {type(e).__name__}") from None
        if r.status_code >= 400:
            raise ErrorSocialBu(f"subida de {ruta.name}: {r.status_code}")
        fin = time.monotonic() + ESPERA_SUBIDA
        while time.monotonic() < fin:
            estado = self._llamar("GET", "/upload_media/status", params={"key": permiso["key"]})
            if estado.get("success"):
                return estado["upload_token"]
            time.sleep(1)
        raise ErrorSocialBu(f"SocialBu no terminó de procesar {ruta.name} en {ESPERA_SUBIDA} s")

    def crear_post(
        self,
        cuentas: list[int],
        contenido: str,
        publicar_en: datetime,
        adjuntos: list[str] | None = None,
        opciones: dict | None = None,
        borrador: bool = True,
        formato: str = "reel",  # SocialBu no distingue reel de short
    ) -> dict:
        """Crea un post (borrador por defecto). `publicar_en` debe llevar zona horaria; se envía en UTC."""
        if publicar_en.tzinfo is None:
            raise ValueError("publicar_en debe llevar zona horaria")
        cuerpo: dict[str, Any] = {
            "accounts": cuentas,
            "content": contenido,
            "publish_at": publicar_en.astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S"),
            "draft": borrador,
        }
        if adjuntos:
            cuerpo["existing_attachments"] = [{"upload_token": t} for t in adjuntos]
        if opciones:
            cuerpo["options"] = opciones
        return self._llamar("POST", "/posts", json=cuerpo)

    def borrar_post(self, post_id: int) -> None:
        self._llamar("DELETE", f"/posts/{post_id}")
