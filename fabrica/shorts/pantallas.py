"""Pantallas de los shorts explicativos: 1080x1920 con fondo claro, número grande, rótulo, pictograma y pie.

El contenido va dentro de la zona segura y por encima de los subtítulos, que ocupan la franja inferior.
"""

from html import escape
from pathlib import Path

from playwright.sync_api import Page, sync_playwright

from fabrica import marca
from fabrica.produccion.zona_segura import (
    ALTO,
    ANCHO,
    MARGEN_DERECHO,
    MARGEN_IZQUIERDO,
    MARGEN_SUPERIOR,
)
from fabrica.shorts.guion import Short
from fabrica.shorts.pictogramas import svg

FONDO = "#fbf8ff"
TEXTO = "#1a1030"
TEXTO_SUAVE = "#5c5575"
TAMANOS_ROTULO = (92, 80, 70, 60)  # de mayor a menor; se baja si no cabe en una línea
ALTO_CONTENIDO = 880  # desde MARGEN_SUPERIOR; debajo van los subtítulos


def html_pantalla(
    titulo: str, numero: int, rotulo: str, pictograma: str, pie: str, rotulo_px: int
) -> str:
    return f"""<!doctype html><html lang="es"><meta charset="utf-8"><style>
*{{box-sizing:border-box;margin:0}}
body{{width:{ANCHO}px;height:{ALTO}px;background:{FONDO};color:{TEXTO};font-family:{marca.FUENTE};
position:relative;overflow:hidden}}
body::before{{content:"";position:absolute;right:-300px;top:-300px;width:800px;height:800px;border-radius:50%;
background:radial-gradient(circle,{marca.VIOLETA}22,transparent 68%)}}
.zona{{position:absolute;left:{MARGEN_IZQUIERDO}px;right:{MARGEN_DERECHO}px;top:{MARGEN_SUPERIOR}px;
height:{ALTO_CONTENIDO}px;display:flex;flex-direction:column;align-items:center;text-align:center}}
.titulo{{font-size:38px;font-weight:700;color:{TEXTO_SUAVE};letter-spacing:.5px;height:46px;
white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:100%}}
.numero{{font-size:200px;line-height:1;font-weight:900;color:{marca.MAGENTA};margin-top:10px}}
.rotulo{{font-size:{rotulo_px}px;font-weight:800;letter-spacing:-1px;text-transform:uppercase;white-space:nowrap;
margin-top:4px}}
.dibujo{{margin-top:40px;color:{marca.VIOLETA};height:340px}}
.pie{{font-size:46px;font-weight:600;color:{TEXTO_SUAVE};margin-top:30px;max-width:100%}}
</style><body><div class="zona">
<div class="titulo" id="titulo">{escape(titulo)}</div>
<div class="numero">{numero}</div>
<div class="rotulo" id="rotulo">{escape(rotulo)}</div>
<div class="dibujo">{svg(pictograma, 340, marca.VIOLETA)}</div>
<div class="pie">{escape(pie)}</div>
</div></body></html>"""


def _cabe(page: Page) -> bool:
    """El rótulo cabe en una línea y la zona no desborda."""
    return page.evaluate(
        "() => { const z = document.querySelector('.zona'), r = document.getElementById('rotulo');"
        " return r.scrollWidth <= z.clientWidth && z.scrollHeight <= z.clientHeight + 1; }"
    )


def renderizar(short: Short, destino: Path) -> list[Path]:
    """Escribe pantalla-01.png, pantalla-02.png... en `destino` y devuelve sus rutas."""
    destino.mkdir(parents=True, exist_ok=True)
    rutas: list[Path] = []
    with sync_playwright() as p:
        navegador = p.chromium.launch()
        page = navegador.new_page(viewport={"width": ANCHO, "height": ALTO})
        for n, pan in enumerate(short.pantallas, 1):
            for px in TAMANOS_ROTULO:
                page.set_content(
                    html_pantalla(short.titulo, n, pan.rotulo, pan.pictograma, pan.pie, px)
                )
                if _cabe(page):
                    break
            else:
                raise RuntimeError(f"La pantalla {n} no cabe ni con el rótulo más pequeño")
            ruta = destino / f"pantalla-{n:02d}.png"
            page.screenshot(path=ruta)
            rutas.append(ruta)
        navegador.close()
    return rutas
