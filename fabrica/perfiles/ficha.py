"""Ficha del perfil: vive fuera del repositorio, en ~/.config/mi-fabrica/perfiles/<perfil>/.

Contiene `perfil.toml` (nombre, nicho, perfil de Hermes y texto de perfil) y los ficheros
`hechos.md`, `catalogo.md` y `temas.md`, con el formato de líneas «- » de siempre."""

import os
import re
import tomllib
from dataclasses import dataclass
from pathlib import Path

NOMBRE_VALIDO = re.compile(r"^[a-z0-9-]{1,32}$")
PERFIL_POR_DEFECTO = "codeia"
FICHEROS = ("perfil.toml", "hechos.md", "catalogo.md", "temas.md")


class FichaInvalida(Exception):
    """La ficha falta, está incompleta o el nombre del perfil no es válido."""


def base() -> Path:
    return Path(
        os.environ.get("FABRICA_PERFILES_DIR", Path.home() / ".config" / "mi-fabrica" / "perfiles")
    )


def validar_nombre(nombre: str) -> str:
    if not NOMBRE_VALIDO.match(nombre or ""):
        raise FichaInvalida(f"Nombre de perfil no válido: {nombre!r}")
    return nombre


def activo() -> str:
    """Perfil activo: FABRICA_PERFIL, o codeia mientras sea el único perfil."""
    return validar_nombre(os.environ.get("FABRICA_PERFIL", PERFIL_POR_DEFECTO))


def carpeta(nombre: str | None = None) -> Path:
    raiz = base().resolve()
    ruta = (raiz / validar_nombre(activo() if nombre is None else nombre)).resolve()
    if ruta.parent != raiz:
        raise FichaInvalida(f"La ficha de {nombre!r} queda fuera de {raiz}")
    return ruta


def fichero(nombre_fichero: str, perfil: str | None = None) -> Path:
    if nombre_fichero not in FICHEROS:
        raise FichaInvalida(f"Fichero de ficha no permitido: {nombre_fichero!r}")
    return carpeta(perfil) / nombre_fichero


@dataclass(frozen=True)
class Ficha:
    nombre: str
    nicho: str
    perfil: str
    hermes: str


def cargar(perfil: str | None = None) -> Ficha:
    ruta = fichero("perfil.toml", perfil)
    if not ruta.is_file():
        raise FichaInvalida(f"Falta la ficha del perfil: {ruta}")
    datos = tomllib.loads(ruta.read_text(encoding="utf-8"))
    faltan = [
        c for c in ("nombre", "nicho", "perfil", "hermes") if not str(datos.get(c, "")).strip()
    ]
    if faltan:
        raise FichaInvalida(f"A la ficha {ruta} le faltan: {', '.join(faltan)}")
    return Ficha(datos["nombre"], datos["nicho"], datos["perfil"], datos["hermes"])
