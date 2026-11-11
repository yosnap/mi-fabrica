"""Renderiza un carrusel a PNG (1080x1350, formato vertical de Instagram y LinkedIn) con la marca CodeIA.

Comprobación de calidad: se usa el texto más grande que quepa; si no cabe ni con el mínimo legible,
falla en vez de entregar una imagen cortada.
"""

import base64
import hashlib
import logging
from functools import lru_cache
from html import escape
from pathlib import Path

from PIL import Image
from playwright.sync_api import Page, sync_playwright

from fabrica import marca
from fabrica.estaciones.carrusel import Carrusel, Diapositiva
from fabrica.produccion.visuales import CSS as CSS_VISUAL
from fabrica.produccion.visuales import TINTA, TINTA_SUAVE, html_visual, visual_de

log = logging.getLogger("fabrica.carrusel_png")

ANCHO, ALTO = 1080, 1350
TAMANO_TITULO = (96, 84, 76, 68, 60)  # de mayor a menor
TAMANO_PUNTO = (56, 50, 44, 40, 36, 32)  # 32 px sigue leyéndose en un móvil
FONDO = "#f7f3fc"


def navegador_instalado() -> bool:
    """True si Playwright puede abrir su Chromium; si no, hay que instalarlo."""
    try:
        with sync_playwright() as p:
            p.chromium.launch().close()
    except Exception:  # noqa: BLE001 - cualquier fallo al abrirlo significa que no está utilizable
        return False
    return True


@lru_cache(maxsize=1)
def _logo() -> str:
    return "data:image/png;base64," + base64.b64encode(marca.LOGO.read_bytes()).decode()


def _cuerpo(d: Diapositiva, n: int, total: int, px_punto: int, px_titulo: int) -> tuple[str, str]:
    """(clase, HTML) del cuerpo: portada, cierre o diapositiva interior con su visual."""
    ante = f'<div class="ante">{escape(d.antetitulo.upper())}</div>' if d.antetitulo else ""
    acento = f'<span class="acento">{escape(d.acento)}</span>' if d.acento else ""
    if n == 1:
        titular = (
            f'<h1 style="font-size:{round(px_titulo * 1.3)}px">{escape(d.titulo)}{acento}</h1>'
        )
        apoyo = f'<p class="apoyo" style="font-size:{px_punto}px">{escape(d.texto)}</p>'
        return "", f'<div id="cabeza">{ante}{titular}</div>{apoyo if d.texto else ""}'
    titular = f'<h1 style="font-size:{px_titulo}px">{escape(d.titulo)}{acento}</h1>'
    if n == total:
        return "centro", (
            f'<img class="logo" src="{_logo()}" alt="CodeIA"><div id="cabeza">{ante}{titular}</div>'
            f'<div class="url">{marca.WEB}</div>'
            f'<p class="apoyo" style="font-size:{px_punto}px">Únete a la comunidad en Discord</p>'
        )
    visual = visual_de(d)
    grafico = html_visual(visual, px_punto) if visual else ""
    return "", f'<div id="cabeza">{ante}{titular}</div>{grafico}'


def html_diapositiva(
    d: Diapositiva, n: int, total: int, px_punto: int = 48, px_titulo: int = 84
) -> str:
    """HTML de una diapositiva en claro. La portada lleva el titular grande, la última la invitación
    a la comunidad y las interiores el visual que ilustra la idea, ocupando el lienzo."""
    clase, cuerpo = _cuerpo(d, n, total, px_punto, px_titulo)
    pista = "" if n == total else '<span class="pista">Desliza →</span>'
    return f"""<!doctype html><html lang="es"><meta charset="utf-8"><style>
*{{box-sizing:border-box;margin:0;padding:0}}
body{{width:{ANCHO}px;height:{ALTO}px;color:{TINTA};font-family:{marca.FUENTE};position:relative;
overflow:hidden;background:{FONDO};-webkit-font-smoothing:antialiased}}
.mancha{{position:absolute;border-radius:50%;filter:blur(130px)}}
#m1{{width:760px;height:760px;background:{marca.VIOLETA};right:-260px;top:-240px;opacity:.34}}
#m2{{width:700px;height:700px;background:{marca.MAGENTA};left:-300px;bottom:-300px;opacity:.26}}
#rejilla{{position:absolute;inset:0;background-image:linear-gradient({TINTA}0b 1px,transparent 1px),
linear-gradient(90deg,{TINTA}0b 1px,transparent 1px);background-size:90px 90px;
mask-image:radial-gradient(ellipse at 50% 45%,#000 25%,transparent 78%)}}
.hoja{{position:absolute;inset:0;padding:56px 70px 44px;display:flex;flex-direction:column}}
.cabecera{{display:flex;justify-content:space-between;align-items:center}}
.cabecera img{{height:54px}}
.cuenta{{font-size:30px;font-weight:700;color:{TINTA_SUAVE};letter-spacing:2px}}
#cuerpo{{flex:1;min-height:0;overflow:hidden;display:flex;flex-direction:column;justify-content:center;gap:44px;
padding:30px 0}}
#cuerpo.centro{{align-items:center;text-align:center}}
.ante{{font-size:30px;font-weight:800;letter-spacing:5px;color:{marca.MAGENTA};margin-bottom:18px}}
h1{{line-height:1.04;font-weight:900;letter-spacing:-.035em;overflow-wrap:anywhere}}
.acento{{display:block;color:{marca.MAGENTA}}}
.apoyo{{line-height:1.25;color:{TINTA_SUAVE};font-weight:500;overflow-wrap:anywhere}}
.logo{{height:150px}}
.url{{padding:26px 64px;border-radius:999px;background:linear-gradient(90deg,{marca.VIOLETA},{marca.MAGENTA});
color:#fff;font-size:84px;font-weight:900;letter-spacing:-2px;box-shadow:0 0 90px {marca.VIOLETA}55}}
.pie{{display:flex;justify-content:space-between;align-items:center;font-size:30px;font-weight:700;color:{TINTA_SUAVE};
min-height:60px}}
.pista{{color:#fff;background:linear-gradient(90deg,{marca.VIOLETA},{marca.MAGENTA});padding:12px 30px;border-radius:999px}}
{CSS_VISUAL}</style><body>
<div class="mancha" id="m1"></div><div class="mancha" id="m2"></div><div id="rejilla"></div>
<div class="hoja"><div class="cabecera"><img src="{_logo()}" alt="CodeIA"><span class="cuenta">{n:02d}/{total:02d}</span></div>
<div id="cuerpo" class="{clase}">{cuerpo}</div>
<div class="pie"><span>{marca.WEB}</span>{pista}</div></div>
</body></html>"""


def _cabe(page: Page) -> bool:
    """El contenido no desborda la zona entre la cabecera y el pie, ni a lo alto ni a lo ancho."""
    return page.evaluate(
        "() => { const c = document.getElementById('cuerpo');"
        " return c.scrollHeight <= c.clientHeight + 1 && c.scrollWidth <= c.clientWidth + 1; }"
    )


def _ajustar(page: Page, d: Diapositiva, n: int, total: int) -> bool:
    """Deja la diapositiva puesta en la página con el texto más grande que quepa; False si no cabe."""
    for px_titulo in TAMANO_TITULO:
        for px_punto in TAMANO_PUNTO:
            page.set_content(html_diapositiva(d, n, total, px_punto, px_titulo))
            if _cabe(page):
                return True
    return False


def _variantes(d: Diapositiva) -> list[Diapositiva]:
    """Versiones de la diapositiva de la más completa a la más simple: si el visual del modelo no cabe
    se prueban los pasos de respaldo y, si tampoco, solo el titular."""
    sin_visual = d.model_copy(update={"visual": None})
    solo_titular = d.model_copy(update={"visual": None, "puntos": [], "texto": ""})
    return [d, sin_visual, solo_titular] if d.visual else [d, solo_titular]


def renderizar(carrusel: Carrusel, destino: Path) -> list[Path]:
    """Escribe slide-01.png, slide-02.png... en `destino` y devuelve sus rutas."""
    destino.mkdir(parents=True, exist_ok=True)
    total = len(carrusel.diapositivas)
    rutas: list[Path] = []
    with sync_playwright() as p:
        navegador = p.chromium.launch()
        try:
            page = navegador.new_page(viewport={"width": ANCHO, "height": ALTO})
            for n, d in enumerate(carrusel.diapositivas, 1):
                for i, variante in enumerate(_variantes(d)):
                    if _ajustar(page, variante, n, total):
                        if i:
                            log.warning("Diapositiva %d: el contenido no cabe, se simplifica", n)
                        break
                else:
                    raise RuntimeError(
                        f"La diapositiva {n} no cabe ni con el texto más pequeño legible"
                    )
                ruta = destino / f"slide-{n:02d}.png"
                page.screenshot(path=ruta)
                rutas.append(ruta)
        finally:
            navegador.close()
    return rutas


def sha256(ruta: Path) -> str:
    return hashlib.sha256(ruta.read_bytes()).hexdigest()


def carrusel_a_pdf(rutas: list[Path], destino: Path) -> Path:
    """Une las diapositivas en un PDF de varias páginas: el formato de carrusel nativo de LinkedIn."""
    paginas = [Image.open(r).convert("RGB") for r in rutas]
    destino.parent.mkdir(parents=True, exist_ok=True)
    paginas[0].save(destino, save_all=True, append_images=paginas[1:], format="PDF")
    return destino
