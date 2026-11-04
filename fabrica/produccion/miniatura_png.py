"""Renderiza miniaturas de YouTube (1280x720) con dos estilos y comprueba que se leen a 320 px de ancho.

La comprobación es objetiva: el texto se ajusta al hueco y, a 320 px de ancho, la letra debe medir al
menos TEXTO_MIN_A_320 px; si no cabe con ese tamaño, falla en vez de entregar una miniatura ilegible.
"""

import base64
import io
from html import escape
from pathlib import Path

from PIL import Image
from playwright.sync_api import Page, sync_playwright

from fabrica import marca
from fabrica.estaciones.miniatura import Variante

ANCHO, ALTO = 1280, 720
FACTOR_320 = 320 / ANCHO
TEXTO_MIN_A_320 = 24  # px de letra a 320 px de ancho: se lee en el móvil
TAMANOS = (170, 150, 132, 116, round(TEXTO_MIN_A_320 / FACTOR_320))  # el último es el mínimo
HUECO = (600, 520)  # ancho y alto máximos del bloque de texto
FOTO_MAX = (600, 700)  # la foto ocupa la derecha; texto y foto no pueden solaparse

ESTILOS = ("oscuro", "color")


def _foto_base64(ruta: Path) -> str:
    im = Image.open(ruta).convert("RGBA")
    im.thumbnail((900, 760))
    buffer = io.BytesIO()
    im.save(buffer, "PNG")
    return "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode()


def _logo() -> str:
    return "data:image/png;base64," + base64.b64encode(marca.LOGO.read_bytes()).decode()


def _texto_html(v: Variante) -> str:
    palabras = []
    for p in v.texto.split():
        limpia = p.strip(".,;:!?¡¿").lower()
        clase = ' class="acento"' if limpia == v.resaltar.strip(".,;:!?¡¿").lower() else ""
        palabras.append(f"<span{clase}>{escape(p.upper())}</span>")
    return " ".join(palabras)


def html_miniatura(v: Variante, foto: Path, estilo: str, px: int) -> str:
    if estilo == "oscuro":
        fondo = (
            f"radial-gradient(circle at 85% 30%,{marca.VIOLETA}88,transparent 55%),"
            f"radial-gradient(circle at 10% 100%,{marca.MAGENTA}44,transparent 50%),{marca.FONDO}"
        )
        acento, sombra = marca.MAGENTA, "none"
    else:
        fondo = f"linear-gradient(120deg,{marca.VIOLETA},{marca.MAGENTA})"
        acento, sombra = "#fff04a", "0 6px 0 #0006"
    # Sobre el degradado el logo no se ve: va en una pastilla oscura.
    caja_logo = (
        "background:#0a0614;padding:10px 18px;border-radius:14px;height:74px"
        if estilo == "color"
        else ""
    )
    return f"""<!doctype html><html lang="es"><meta charset="utf-8"><style>
*{{box-sizing:border-box;margin:0}}
body{{width:{ANCHO}px;height:{ALTO}px;background:{fondo};font-family:{marca.FUENTE};
position:relative;overflow:hidden}}
img.logo{{position:absolute;left:56px;top:44px;height:54px;{caja_logo}}}
.foto{{position:absolute;right:0;bottom:0;max-width:{FOTO_MAX[0]}px;max-height:{FOTO_MAX[1]}px;
filter:drop-shadow(0 0 28px #0008)}}
.texto{{position:absolute;left:56px;top:130px;width:{HUECO[0]}px;max-height:{HUECO[1]}px;
font-size:{px}px;line-height:1.02;font-weight:900;color:#fff;letter-spacing:-2px;
text-shadow:{sombra};overflow:visible}}
.acento{{color:{acento}}}
</style><body>
<img class="logo" src="{_logo()}" alt="">
<div class="texto" id="texto">{_texto_html(v)}</div>
<img class="foto" src="{_foto_base64(foto)}" alt="">
</body></html>"""


def _cabe(page: Page) -> bool:
    """El texto cabe en su hueco y no pisa a la foto."""
    return page.evaluate(
        "([w, h]) => { const t = document.getElementById('texto');"
        " const f = document.querySelector('.foto').getBoundingClientRect();"
        " const r = document.createRange(); r.selectNodeContents(t);"
        " const caja = r.getBoundingClientRect();"
        " return t.scrollWidth <= w + 1 && t.scrollHeight <= h + 1 && caja.right <= f.left; }",
        list(HUECO),
    )


def renderizar(v: Variante, foto: Path, estilo: str, destino: Path) -> Path:
    """Escribe la miniatura en `destino` y devuelve su ruta."""
    if estilo not in ESTILOS:
        raise ValueError(f"Estilo desconocido: {estilo}")
    destino.parent.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        navegador = p.chromium.launch()
        page = navegador.new_page(viewport={"width": ANCHO, "height": ALTO})
        for px in TAMANOS:
            page.set_content(html_miniatura(v, foto, estilo, px))
            if _cabe(page):
                break
        else:
            raise RuntimeError(f"El texto {v.texto!r} no cabe con letra legible a 320 px")
        page.screenshot(path=destino)
        navegador.close()
    return destino


def version_320(ruta: Path) -> Path:
    """Copia reducida a 320 px de ancho, para revisar a ojo cómo se ve en el móvil."""
    im = Image.open(ruta)
    salida = ruta.with_name(ruta.stem + "-320.png")
    im.resize((320, round(320 * ALTO / ANCHO))).save(salida)
    return salida
