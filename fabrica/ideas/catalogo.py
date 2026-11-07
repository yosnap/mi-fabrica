"""Catálogo de lo que Paulo ofrece. Es la única fuente de «qué se ofrece a la comunidad»."""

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
