"""Almacén donde se aloja la guía en PDF: interfaz común y selección por perfil.

El perfil elige con `almacen_guias` en su `perfil.toml` ("bunny" o "drive"); las credenciales viven en
el `env` del perfil. Ambos se editan desde Ajustes del panel (`fabrica/guia/configuracion.py`). Sin almacén elegido no se sube nada y no es un error. Los mensajes de error dicen
qué falta o qué falló, nunca el valor de una clave."""

import re
from pathlib import Path
from typing import Protocol

import httpx

from fabrica.perfiles import ficha
from fabrica.perfiles.claves import ajustes_de
from fabrica.settings import Settings

NOMBRE_VALIDO = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
TIEMPO_ESPERA_S = 60.0


class AlmacenIncompleto(Exception):
    """Al almacén elegido le falta configuración (o la que hay no sirve)."""


class ErrorDeSubida(Exception):
    """La subida falló; el mensaje no contiene claves ni cabeceras."""


class Almacen(Protocol):
    nombre: str

    def subir(self, pdf_path: Path, nombre: str) -> str:
        """Sube el PDF con ese nombre de fichero y devuelve su URL pública."""
        ...

    def borrar(self, nombre: str) -> None:
        """Borra del almacén el fichero con ese nombre (lo usa la prueba de conexión)."""
        ...


def comprobar_nombre(nombre: str) -> str:
    if not NOMBRE_VALIDO.match(nombre or ""):
        raise ErrorDeSubida(f"Nombre de fichero no válido para el almacén: {nombre!r}")
    return nombre


def exigir(almacen: str, **valores: str) -> None:
    """Lanza `AlmacenIncompleto` con los nombres (no los valores) de lo que esté vacío."""
    faltan = [clave for clave, valor in valores.items() if not (valor or "").strip()]
    if faltan:
        raise AlmacenIncompleto(
            f"Al almacén «{almacen}» le falta configurar en el env del perfil: {', '.join(faltan)}"
        )


def construir(nombre: str, a: Settings, cliente: httpx.Client | None = None) -> Almacen:
    """El almacén `nombre` con la configuración de `a`; lanza `AlmacenIncompleto` si no basta."""
    if nombre == "bunny":
        from fabrica.guia.bunny import Bunny

        return Bunny.desde_ajustes(a, cliente)
    if nombre == "drive":
        from fabrica.guia.drive import Drive

        return Drive.desde_ajustes(a, cliente)
    raise AlmacenIncompleto(
        f"almacen_guias debe ser uno de: {', '.join(ficha.ALMACENES_GUIAS)}, no {nombre!r}"
    )


def nombre_elegido(perfil: str) -> str:
    """Almacén que el perfil eligió en su ficha; vacío si no tiene ninguno."""
    return ficha.cargar(perfil).almacen_guias


def almacen_de(perfil: str) -> Almacen | None:
    """Almacén del perfil, o `None` si no eligió ninguno. Lanza `AlmacenIncompleto` si falta algo."""
    nombre = nombre_elegido(perfil)
    if not nombre:
        return None
    return construir(nombre, ajustes_de(perfil))
