"""De qué se habla en CodeIA: los temas que marcan la línea de las ideas."""

from pathlib import Path

from fabrica.ideas.catalogo import elementos as _lineas

RUTA = Path(__file__).resolve().parents[2] / "docs" / "temas-codeia.md"


def elementos(ruta: Path = RUTA) -> list[str]:
    """Líneas del fichero de temas que empiezan por «- »; vacío si no existe."""
    return _lineas(ruta)
