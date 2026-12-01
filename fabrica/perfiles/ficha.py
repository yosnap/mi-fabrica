"""Ficha del perfil: vive fuera del repositorio, en ~/.config/mi-fabrica/perfiles/<perfil>/.

Contiene `perfil.toml` (nombre, nicho, perfil de Hermes y texto de perfil) y los ficheros
`hechos.md`, `catalogo.md` y `temas.md`, con el formato de líneas «- » de siempre."""

import os
import re
import tomllib
from collections.abc import Callable, Iterator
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
# Radar de la competencia: domingo a las 20:00 y cinco piezas en el resumen salvo que el perfil diga otra cosa.
CRON_RADAR_POR_DEFECTO = "0 20 * * 0"
PIEZAS_RESUMEN_POR_DEFECTO = 5
LIMITE_BUSQUEDA_CEREBRO = 20
MAX_NOTAS_CEREBRO = 3
COLOR_MARCA = re.compile(r"^#[0-9a-fA-F]{6}$")
LOGO_MARCA = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}\.(png|jpg|jpeg|webp)$")
MAX_AUTOR_PANEL = 40
# Etiqueta de público que el reel muestra arriba (mayúsculas en pantalla).
MAX_PUBLICO = 40
# Almacenes donde se aloja la guía en PDF al aprobar; vacío: no se sube a ninguno.
ALMACENES_GUIAS = ("bunny", "drive")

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
    # Radar semanal de la competencia: None si el perfil no tiene bloque [radar].
    radar: "ConfigRadar | None" = None
    # Nombre con el que el panel firma las decisiones; vacío: se firma con el nombre del perfil.
    autor_panel: str = ""
    # Marca del perfil en el panel: None si no define el bloque [marca].
    marca: "Marca | None" = None
    # Conocimiento desde el MCP del cerebro de AgoraOne: None si no define [cerebro].
    cerebro: "ConfigCerebro | None" = None
    # Dónde se aloja la guía al aprobar: "bunny", "drive" o vacío (no se sube).
    almacen_guias: str = ""
    # Etiqueta fija de público del reel («Para quien programa con Claude»); vacía: no se muestra.
    publico: str = ""


@dataclass(frozen=True)
class ConfigCerebro:
    """Bloque `[cerebro]` de `perfil.toml`: qué carpetas del vault pertenecen a este perfil."""

    activo: bool
    carpetas: tuple[str, ...]
    limite_busqueda: int = LIMITE_BUSQUEDA_CEREBRO
    max_notas: int = MAX_NOTAS_CEREBRO


@dataclass(frozen=True)
class Marca:
    """Bloque `[marca]` de `perfil.toml`: color de acento (#rrggbb) y logo (fichero de la carpeta de la ficha)."""

    color: str = ""
    logo: str = ""


@dataclass(frozen=True)
class ConfigRadar:
    """Bloque `[radar]` de `perfil.toml`: qué se puntúa de la competencia y cuándo."""

    activo: bool
    criterios: str
    categorias: tuple[str, ...]
    tope_corrida_usd: Decimal
    cron: str = CRON_RADAR_POR_DEFECTO
    piezas_resumen: int = PIEZAS_RESUMEN_POR_DEFECTO


def _radar(datos: dict, ruta: Path) -> "ConfigRadar | None":
    bloque = datos.get("radar")
    if bloque is None:
        return None
    if not isinstance(bloque, dict):
        raise FichaInvalida(f"[radar] de {ruta} debe ser una tabla")

    def invalido(que: str) -> FichaInvalida:
        return FichaInvalida(f"[radar] de {ruta}: {que}")

    activo = bloque.get("activo", False)
    if not isinstance(activo, bool):
        raise invalido("activo debe ser true o false")
    cron = bloque.get("cron", CRON_RADAR_POR_DEFECTO)
    if not isinstance(cron, str) or len(cron.split()) != 5:
        raise invalido("cron debe ser una expresión de cinco campos")
    piezas = bloque.get("piezas_resumen", PIEZAS_RESUMEN_POR_DEFECTO)
    if isinstance(piezas, bool) or not isinstance(piezas, int) or not 1 <= piezas <= 20:
        raise invalido("piezas_resumen debe ser un entero entre 1 y 20")
    criterios = bloque.get("criterios", "")
    if not isinstance(criterios, str):
        raise invalido("criterios debe ser un texto")
    categorias = bloque.get("categorias", [])
    if not isinstance(categorias, list) or not all(
        isinstance(c, str) and c.strip() for c in categorias
    ):
        raise invalido("categorias debe ser una lista de textos no vacíos")
    tope = bloque.get("tope_corrida_usd")
    if tope is not None and (
        isinstance(tope, bool) or not isinstance(tope, (int, float)) or tope <= 0
    ):
        raise invalido("tope_corrida_usd debe ser un número mayor que 0")
    if activo:
        # Un radar activo sin criterios, categorías o tope gastaría sin saber qué puntuar ni hasta cuánto.
        if not criterios.strip():
            raise invalido("con activo = true hacen falta los criterios")
        if not categorias:
            raise invalido("con activo = true hace falta al menos una categoría")
        if tope is None:
            raise invalido("con activo = true hace falta tope_corrida_usd")
    return ConfigRadar(
        activo=activo,
        criterios=criterios.strip(),
        categorias=tuple(c.strip() for c in categorias),
        tope_corrida_usd=Decimal(str(tope)) if tope is not None else Decimal(0),
        cron=" ".join(cron.split()),
        piezas_resumen=piezas,
    )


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


def _autor_panel(datos: dict, ruta: Path) -> str:
    bruto = datos.get("autor_panel", "")
    if not isinstance(bruto, str):
        raise FichaInvalida(f"autor_panel de {ruta} debe ser un texto, no {bruto!r}")
    autor = " ".join(bruto.split())
    if len(autor) > MAX_AUTOR_PANEL or not autor.isprintable():
        raise FichaInvalida(
            f"autor_panel de {ruta} debe tener como mucho {MAX_AUTOR_PANEL} caracteres"
        )
    return autor


def _publico(datos: dict, ruta: Path) -> str:
    bruto = datos.get("publico", "")
    if not isinstance(bruto, str):
        raise FichaInvalida(f"publico de {ruta} debe ser un texto, no {bruto!r}")
    publico = " ".join(bruto.split())
    if len(publico) > MAX_PUBLICO or not publico.isprintable():
        raise FichaInvalida(f"publico de {ruta} debe tener como mucho {MAX_PUBLICO} caracteres")
    return publico


def _almacen_guias(datos: dict, ruta: Path) -> str:
    bruto = datos.get("almacen_guias", "")
    almacen = bruto.strip().lower() if isinstance(bruto, str) else None
    if almacen is None or (almacen and almacen not in ALMACENES_GUIAS):
        raise FichaInvalida(
            f"almacen_guias de {ruta} debe ser uno de: {', '.join(ALMACENES_GUIAS)}, no {bruto!r}"
        )
    return almacen


def _marca(datos: dict, ruta: Path) -> "Marca | None":
    bloque = datos.get("marca")
    if bloque is None:
        return None
    if not isinstance(bloque, dict):
        raise FichaInvalida(f"[marca] de {ruta} debe ser una tabla")
    color, logo = bloque.get("color", ""), bloque.get("logo", "")
    if not isinstance(color, str) or (color and not COLOR_MARCA.match(color)):
        raise FichaInvalida(f"[marca] de {ruta}: color debe ser un valor #rrggbb")
    if not isinstance(logo, str) or (logo and not LOGO_MARCA.match(logo)):
        raise FichaInvalida(
            f"[marca] de {ruta}: logo debe ser un fichero png, jpg o webp de la carpeta de la ficha"
        )
    return Marca(color=color.lower(), logo=logo)


def normalizar_carpeta(bruto: str) -> str:
    """Carpeta del vault sin barras sobrantes; ValueError si está vacía o contiene `.` o `..`."""
    limpia = "/".join(seg for seg in bruto.replace("\\", "/").strip().strip("/").split("/") if seg)
    if not limpia or any(seg in (".", "..") for seg in limpia.split("/")):
        raise ValueError(f"carpeta no válida: {bruto!r}")
    return limpia


def _normalizar_carpeta(bruto: str, invalido: Callable[[str], Exception]) -> str:
    try:
        return normalizar_carpeta(bruto)
    except ValueError:
        raise invalido(f"carpeta no válida en carpetas: {bruto!r}") from None


def _cerebro(datos: dict, ruta: Path) -> "ConfigCerebro | None":
    bloque = datos.get("cerebro")
    if bloque is None:
        return None
    if not isinstance(bloque, dict):
        raise FichaInvalida(f"[cerebro] de {ruta} debe ser una tabla")

    def invalido(que: str) -> FichaInvalida:
        return FichaInvalida(f"[cerebro] de {ruta}: {que}")

    activo = bloque.get("activo", False)
    if not isinstance(activo, bool):
        raise invalido("activo debe ser true o false")
    brutas = bloque.get("carpetas", [])
    if not isinstance(brutas, list) or not all(isinstance(c, str) for c in brutas):
        raise invalido("carpetas debe ser una lista de textos")
    carpetas = tuple(dict.fromkeys(_normalizar_carpeta(c, invalido) for c in brutas))
    limite = bloque.get("limite_busqueda", LIMITE_BUSQUEDA_CEREBRO)
    if isinstance(limite, bool) or not isinstance(limite, int) or not 1 <= limite <= 20:
        raise invalido("limite_busqueda debe ser un entero entre 1 y 20")
    max_notas = bloque.get("max_notas", MAX_NOTAS_CEREBRO)
    if isinstance(max_notas, bool) or not isinstance(max_notas, int) or not 1 <= max_notas <= 10:
        raise invalido("max_notas debe ser un entero entre 1 y 10")
    if activo and not carpetas:
        raise invalido("con activo = true hace falta al menos una carpeta")
    return ConfigCerebro(
        activo=activo,
        carpetas=carpetas,
        limite_busqueda=limite,
        max_notas=max_notas,
    )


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
        _radar(datos, ruta),
        _autor_panel(datos, ruta),
        _marca(datos, ruta),
        _cerebro(datos, ruta),
        _almacen_guias(datos, ruta),
        _publico(datos, ruta),
    )
