"""Catálogo de lo que Paulo ofrece. Es la única fuente de «qué se ofrece a la comunidad»."""

from dataclasses import dataclass
from pathlib import Path

RUTA = Path(__file__).resolve().parents[2] / "docs" / "catalogo-codeia.md"


def elementos(ruta: Path = RUTA) -> list[str]:
    """Líneas del catálogo que empiezan por «- » (el resto del fichero se ignora)."""
    if not ruta.exists():
        return []
    return [
        linea[2:].strip()
        for linea in ruta.read_text(encoding="utf-8").splitlines()
        if linea.startswith("- ") and linea[2:].strip()
    ]


SECCION_HERRAMIENTAS = "## Herramientas propias"


@dataclass(frozen=True)
class Herramienta:
    nombre: str
    descripcion: str


def herramientas_propias(ruta: Path = RUTA) -> list[Herramienta]:
    """Herramientas de la sección «## Herramientas propias»: nombre antes de «:», descripción después.

    Solo cuentan las líneas «- Nombre: descripción» de esa sección; termina en el siguiente «## »."""
    if not ruta.exists():
        return []
    herramientas: list[Herramienta] = []
    dentro = False
    for linea in ruta.read_text(encoding="utf-8").splitlines():
        if linea.startswith("## "):
            dentro = linea.strip() == SECCION_HERRAMIENTAS
            continue
        if not dentro or not linea.startswith("- "):
            continue
        nombre, separador, descripcion = linea[2:].partition(":")
        if separador and nombre.strip() and descripcion.strip():
            herramientas.append(Herramienta(nombre.strip(), descripcion.strip()))
    return herramientas
