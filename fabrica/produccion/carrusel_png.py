"""Renderiza un carrusel a PNG (1080x1350, formato vertical de Instagram y LinkedIn) con la marca CodeIA.

Comprobación de calidad: si el texto no cabe se reduce el cuerpo hasta un mínimo legible; si ni
así cabe, falla en vez de entregar una imagen cortada.
"""

import base64
import hashlib
from html import escape
from pathlib import Path

from PIL import Image
from playwright.sync_api import Page, sync_playwright

from fabrica import marca
from fabrica.estaciones.carrusel import Carrusel

ANCHO, ALTO = 1080, 1350
TAMANO_CUERPO = (48, 44, 40, 36)  # de mayor a menor; 36 px sigue leyéndose en un móvil


def navegador_instalado() -> bool:
    """True si Playwright encuentra su Chromium; si no, hay que instalarlo."""
    with sync_playwright() as p:
        return Path(p.chromium.executable_path).exists()


def _logo() -> str:
    return "data:image/png;base64," + base64.b64encode(marca.LOGO.read_bytes()).decode()


def html_diapositiva(
    titulo: str, texto: str, n: int, total: int, cuerpo_px: int, para_reel: bool = False
) -> str:
    """HTML de una diapositiva. Con `para_reel` se omite la interfaz de carrusel (contador y pista)."""
    primera, ultima = n == 1, n == total
    cuenta = "" if para_reel else f'<div class="cuenta">{n:02d}/{total:02d}</div>'
    titulo_px = 92 if primera else 70
    pista = "" if ultima or para_reel else '<div class="pista">Desliza →</div>'
    return f"""<!doctype html><html lang="es"><meta charset="utf-8"><style>
*{{box-sizing:border-box;margin:0}}
body{{width:{ANCHO}px;height:{ALTO}px;background:{marca.FONDO};color:{marca.TEXTO};
font-family:{marca.FUENTE};padding:90px;display:flex;flex-direction:column;position:relative;overflow:hidden}}
body::before{{content:"";position:absolute;right:-260px;top:-260px;width:720px;height:720px;border-radius:50%;
background:radial-gradient(circle,{marca.VIOLETA}55,transparent 68%)}}
.cabecera{{display:flex;justify-content:space-between;align-items:center;position:relative}}
.cabecera img{{height:64px}}
.cuenta{{font-size:34px;color:{marca.TEXTO_SUAVE};letter-spacing:2px}}
.centro{{flex:1;display:flex;flex-direction:column;justify-content:center;gap:44px;position:relative}}
.barra{{width:120px;height:10px;border-radius:5px;background:linear-gradient(90deg,{marca.VIOLETA},{marca.MAGENTA})}}
h1{{font-size:{titulo_px}px;line-height:1.08;font-weight:800;letter-spacing:-1px}}
.texto{{font-size:{cuerpo_px}px;line-height:1.35;color:{marca.TEXTO_SUAVE}}}
.pie{{display:flex;justify-content:space-between;font-size:34px;color:{marca.TEXTO_SUAVE};position:relative}}
.pista{{color:{marca.MAGENTA};font-weight:700}}
</style><body>
<div class="cabecera"><img src="{_logo()}" alt="CodeIA">{cuenta}</div>
<div class="centro"><div class="barra"></div><h1>{escape(titulo)}</h1>
<div class="texto" id="texto">{escape(texto)}</div></div>
<div class="pie"><span>{marca.WEB}</span>{pista}</div>
</body></html>"""


def _cabe(page: Page) -> bool:
    """El contenido central no desborda su caja ni se sale del lienzo."""
    return page.evaluate(
        "() => { const c = document.querySelector('.centro');"
        " return c.scrollHeight <= c.clientHeight + 1 && document.body.scrollHeight <= innerHeight + 1; }"
    )


def renderizar(carrusel: Carrusel, destino: Path, para_reel: bool = False) -> list[Path]:
    """Escribe slide-01.png, slide-02.png... en `destino` y devuelve sus rutas."""
    destino.mkdir(parents=True, exist_ok=True)
    total = len(carrusel.diapositivas)
    rutas: list[Path] = []
    with sync_playwright() as p:
        navegador = p.chromium.launch()
        page = navegador.new_page(viewport={"width": ANCHO, "height": ALTO})
        for n, d in enumerate(carrusel.diapositivas, 1):
            for px in TAMANO_CUERPO:
                page.set_content(html_diapositiva(d.titulo, d.texto, n, total, px, para_reel))
                if _cabe(page):
                    break
            else:
                raise RuntimeError(
                    f"La diapositiva {n} no cabe ni con el texto más pequeño legible"
                )
            ruta = destino / f"slide-{n:02d}.png"
            page.screenshot(path=ruta)
            rutas.append(ruta)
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
