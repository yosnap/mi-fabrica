"""Ficha del perfil: vive fuera del repositorio, en ~/.config/mi-fabrica/perfiles/<perfil>/.

Contiene `perfil.toml` (nombre, nicho, perfil de Hermes y texto de perfil) y los ficheros
`hechos.md`, `catalogo.md` y `temas.md`, con el formato de líneas «- » de siempre."""

import os
import re
import tomllib
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path
from urllib.parse import urlparse

NOMBRE_VALIDO = re.compile(r"^[a-z0-9-]{1,32}$")
PERFIL_POR_DEFECTO = "codeia"
FICHEROS = ("perfil.toml", "hechos.md", "catalogo.md", "temas.md")
# Ficheros de la ficha que pueden faltar: sin ellos el perfil produce, pero no publica.
OPCIONALES = ("destinos.toml",)

# Perfil de la corrida en curso: tiene prioridad sobre FABRICA_PERFIL, que solo es el de las
# tareas manuales y de los comandos.
_en_curso: ContextVar[str | None] = ContextVar("perfil_en_curso", default=None)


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
    """Perfil activo: el de la corrida en curso o, fuera de una, FABRICA_PERFIL (por defecto codeia)."""
    en_curso = _en_curso.get()
    if en_curso is not None:
        return en_curso
    return validar_nombre(os.environ.get("FABRICA_PERFIL", PERFIL_POR_DEFECTO))


@contextmanager
def en_perfil(perfil: str) -> Iterator[None]:
    """Dentro del bloque, `activo()` devuelve ese perfil (el de la corrida que se ejecuta)."""
    token = _en_curso.set(validar_nombre(perfil))
    try:
        yield
    finally:
        _en_curso.reset(token)


def perfiles_con_ficha() -> list[str]:
    """Perfiles con carpeta y `perfil.toml` en la base de fichas, por orden alfabético."""
    raiz = base()
    if not raiz.is_dir():
        return []
    return sorted(
        d.name
        for d in raiz.iterdir()
        if NOMBRE_VALIDO.match(d.name) and (d / "perfil.toml").is_file()
    )


def carpeta(nombre: str | None = None) -> Path:
    raiz = base().resolve()
    ruta = (raiz / validar_nombre(activo() if nombre is None else nombre)).resolve()
    if ruta.parent != raiz:
        raise FichaInvalida(f"La ficha de {nombre!r} queda fuera de {raiz}")
    return ruta


def fichero(nombre_fichero: str, perfil: str | None = None) -> Path:
    if nombre_fichero not in (*FICHEROS, *OPCIONALES):
        raise FichaInvalida(f"Fichero de ficha no permitido: {nombre_fichero!r}")
    return carpeta(perfil) / nombre_fichero


@dataclass(frozen=True)
class Ficha:
    nombre: str
    nicho: str
    perfil: str
    hermes: str
    # Gasto máximo diario en modelos (USD). None: sin tope.
    tope_diario_usd: Decimal | None = None
    # Web pública del perfil (https://…): de su blog salen las ideas. Vacía si no tiene.
    web: str = ""


def _tope(datos: dict, ruta: Path) -> Decimal | None:
    if "tope_diario_usd" not in datos:
        return None
    bruto = datos["tope_diario_usd"]
    try:
        if isinstance(bruto, bool) or not isinstance(bruto, (int, float)):
            raise InvalidOperation
        tope = Decimal(str(bruto))
        if not tope.is_finite() or tope <= 0:
            raise InvalidOperation
    except InvalidOperation:
        raise FichaInvalida(
            f"tope_diario_usd de {ruta} debe ser un número mayor que 0, no {bruto!r}"
        ) from None
    return tope


def _web(datos: dict, ruta: Path) -> str:
    bruto = datos.get("web", "")
    if not isinstance(bruto, str):
        raise FichaInvalida(f"web de {ruta} debe ser un texto, no {bruto!r}")
    web = bruto.strip().rstrip("/")
    if web and urlparse(web).scheme not in ("http", "https"):
        raise FichaInvalida(f"web de {ruta} debe empezar por http:// o https://, no {bruto!r}")
    return web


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
    return Ficha(
        datos["nombre"],
        datos["nicho"],
        datos["perfil"],
        datos["hermes"],
        _tope(datos, ruta),
        _web(datos, ruta),
    )
