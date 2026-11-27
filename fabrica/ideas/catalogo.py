"""Catálogo de lo que el perfil ofrece. Es la única fuente de «qué se ofrece a la comunidad»."""

from dataclasses import dataclass
from pathlib import Path

from fabrica.perfiles import ficha


def ruta() -> Path:
    return ficha.fichero("catalogo.md")


def elementos(fichero: Path | None = None) -> list[str]:
    """Líneas del catálogo que empiezan por «- » (el resto del fichero se ignora)."""
    fichero = fichero or ruta()
    if not fichero.exists():
        return []
    return [
        linea[2:].strip()
        for linea in fichero.read_text(encoding="utf-8").splitlines()
        if linea.startswith("- ") and linea[2:].strip()
    ]


NO_DESCARGABLE = "no se ofrece para descargar"


def ofertable(elemento: str) -> bool:
    """Si el elemento puede ser la oferta del cierre: lo que no se descarga solo se enseña."""
    return NO_DESCARGABLE not in elemento.lower()


SECCION_HERRAMIENTAS = "## Herramientas propias"


@dataclass(frozen=True)
class Herramienta:
    nombre: str
    descripcion: str


def herramientas_propias(fichero: Path | None = None) -> list[Herramienta]:
    """Herramientas de la sección «## Herramientas propias»: nombre antes de «:», descripción después.

    Solo cuentan las líneas «- Nombre: descripción» de esa sección; termina en el siguiente «## »."""
    fichero = fichero or ruta()
    if not fichero.exists():
        return []
    herramientas: list[Herramienta] = []
    dentro = False
    for linea in fichero.read_text(encoding="utf-8").splitlines():
        if linea.startswith("## "):
            dentro = linea.strip() == SECCION_HERRAMIENTAS
            continue
        if not dentro or not linea.startswith("- "):
            continue
        nombre, separador, descripcion = linea[2:].partition(":")
        if separador and nombre.strip() and descripcion.strip():
            herramientas.append(Herramienta(nombre.strip(), descripcion.strip()))
    return herramientas
