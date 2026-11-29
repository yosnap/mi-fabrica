"""Los tests de integración usan un SQLite temporal (el de la fábrica lo fija el conftest raíz por test;
aquí el de DBOS) y unas fotos sintéticas: sin red ni servicios externos, sin tocar datos reales."""

import json

import pytest
from PIL import Image, ImageDraw

EXPRESIONES = ("sorpresa", "serio")


def _figura(ruta, tono: int) -> None:
    """Figura con fondo transparente (cabeza y torso) que no toca el borde, como un recorte real."""
    im = Image.new("RGBA", (300, 500), (0, 0, 0, 0))
    dibujo = ImageDraw.Draw(im)
    dibujo.ellipse((100, 40, 200, 160), fill=(tono, 120, 90, 255))
    dibujo.rectangle((60, 170, 240, 460), fill=(tono, 90, 140, 255))
    im.save(ruta)


@pytest.fixture(scope="session", autouse=True)
def entorno_temporal(tmp_path_factory):
    raiz = tmp_path_factory.mktemp("integracion")
    fotos = raiz / "fotos"
    fotos.mkdir()
    catalogo = []
    for i, expresion in enumerate(EXPRESIONES):
        _figura(fotos / f"figura-{i}.png", 80 + i * 60)
        catalogo.append({"archivo": f"figura-{i}.png", "expresion": expresion, "usar": True})
    (fotos / "catalogo.json").write_text(json.dumps({"fotos": catalogo}))
    parches = pytest.MonkeyPatch()
    parches.setenv("DBOS_SQLITE_RUTA", str(raiz / "dbos.sqlite"))
    parches.setenv("FOTOS_DIR", str(fotos))
    yield raiz
    parches.undo()
