"""Bunny Storage por su API HTTP: PUT del fichero con la clave de la zona en `AccessKey`."""

import re
from pathlib import Path
from urllib.parse import quote

import httpx

from fabrica.guia.almacen import (
    TIEMPO_ESPERA_S,
    AlmacenIncompleto,
    ErrorDeSubida,
    comprobar_nombre,
    exigir,
)
from fabrica.settings import Settings

HOST_POR_DEFECTO = "storage.bunnycdn.com"
_HOST = re.compile(r"^[a-z0-9]([a-z0-9.-]*[a-z0-9])?$")
_REGION = re.compile(r"^[a-z]{2,4}$")
_SEGMENTO = re.compile(r"^[A-Za-z0-9._-]+$")


def host_de(region: str) -> str:
    """Host de la API: el de por defecto, el de una región («ny» → ny.storage.bunnycdn.com) o uno completo."""
    limpia = (region or "").strip().lower()
    if not limpia:
        return HOST_POR_DEFECTO
    if "." in limpia:
        if not _HOST.match(limpia):
            raise ErrorDeSubida("BUNNY_STORAGE_REGION no es un host válido")
        return limpia
    if not _REGION.match(limpia):
        raise ErrorDeSubida("BUNNY_STORAGE_REGION no es un código de región válido")
    return f"{limpia}.{HOST_POR_DEFECTO}"


def _carpeta(bruta: str) -> str:
    segmentos = [s for s in (bruta or "").strip().strip("/").split("/") if s]
    if not all(_SEGMENTO.match(s) and s not in (".", "..") for s in segmentos):
        raise ErrorDeSubida("BUNNY_STORAGE_CARPETA no es una carpeta válida")
    return "/".join(segmentos)


class Bunny:
    nombre = "bunny"

    def __init__(
        self,
        clave: str,
        zona: str,
        url_publica: str,
        region: str = "",
        carpeta: str = "",
        cliente: httpx.Client | None = None,
    ):
        self._clave = clave
        self._zona = zona
        self._url_publica = url_publica.strip().rstrip("/")
        self._region = region
        self._carpeta = carpeta
        self._cliente = cliente

    @classmethod
    def desde_ajustes(cls, a: Settings, cliente: httpx.Client | None = None) -> "Bunny":
        exigir(
            "bunny",
            BUNNY_STORAGE_CLAVE=a.bunny_storage_clave,
            BUNNY_STORAGE_ZONA=a.bunny_storage_zona,
            BUNNY_URL_PUBLICA=a.bunny_url_publica,
        )
        if not a.bunny_url_publica.strip().lower().startswith("https://"):
            raise AlmacenIncompleto("BUNNY_URL_PUBLICA debe empezar por https://")
        return cls(
            a.bunny_storage_clave.strip(),
            a.bunny_storage_zona.strip(),
            a.bunny_url_publica,
            a.bunny_storage_region,
            a.bunny_storage_carpeta,
            cliente,
        )

    def subir(self, pdf_path: Path, nombre: str) -> str:
        comprobar_nombre(nombre)
        if not _SEGMENTO.match(self._zona):
            raise ErrorDeSubida("BUNNY_STORAGE_ZONA no es un nombre de zona válido")
        carpeta = _carpeta(self._carpeta)
        ruta = "/".join(p for p in (self._zona, carpeta, nombre) if p)
        url = f"https://{host_de(self._region)}/{quote(ruta)}"
        contenido = pdf_path.read_bytes()
        cabeceras = {"AccessKey": self._clave, "Content-Type": "application/octet-stream"}
        cliente = self._cliente or httpx.Client(timeout=TIEMPO_ESPERA_S)
        try:
            respuesta = cliente.put(url, content=contenido, headers=cabeceras)
        except httpx.HTTPError as e:
            raise ErrorDeSubida(f"Bunny no respondió ({type(e).__name__})") from None
        finally:
            if self._cliente is None:
                cliente.close()
        if respuesta.status_code == 401:
            raise ErrorDeSubida("Bunny rechazó la clave de la zona (401)")
        if not 200 <= respuesta.status_code < 300:
            raise ErrorDeSubida(f"Bunny respondió {respuesta.status_code} al subir la guía")
        publica = "/".join(p for p in (self._url_publica, carpeta, nombre) if p)
        return quote(publica, safe=":/")
