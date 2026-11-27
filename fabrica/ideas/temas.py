"""De qué se habla en la comunidad del perfil: los temas que marcan la línea de las ideas."""

from pathlib import Path

from fabrica.ideas.catalogo import elementos as _lineas
from fabrica.perfiles import ficha


def ruta() -> Path:
    return ficha.fichero("temas.md")


def elementos(fichero: Path | None = None) -> list[str]:
    """Líneas del fichero de temas que empiezan por «- »; vacío si no existe."""
    fichero = fichero or ruta()
    return _lineas(fichero)
