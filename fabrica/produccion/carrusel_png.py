"""Renderiza un carrusel a PNG (1080x1350, formato vertical de Instagram y LinkedIn) con la marca CodeIA.

Comprobación de calidad: si el texto no cabe se reduce el cuerpo hasta un mínimo legible; si ni
así cabe, falla en vez de entregar una imagen cortada.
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
from fabrica.produccion.fotos import foto_para
from fabrica.produccion.visuales import CSS as CSS_VISUAL
from fabrica.produccion.visuales import html_visual, visual_de

log = logging.getLogger("fabrica.carrusel_png")

ANCHO, ALTO = 1080, 1350
MARGEN_CABEZA = 40  # el titular debe acabar al menos esto por encima de la cabeza
LIMITE_SIN_FOTO = 560  # sin foto, el titular no baja de aquí para dejar sitio al panel
TAMANO_TITULO = (84, 76, 68, 60)  # de mayor a menor
TAMANO_PUNTO = (40, 37, 34, 32)  # 32 px sigue leyéndose en un móvil


def navegador_instalado() -> bool:
    """True si Playwright encuentra su Chromium; si no, hay que instalarlo."""
    with sync_playwright() as p:
        return Path(p.chromium.executable_path).exists()


@lru_cache(maxsize=1)
def _logo() -> str:
    return "data:image/png;base64," + base64.b64encode(marca.LOGO.read_bytes()).decode()


@lru_cache(maxsize=16)
def _foto_uri(foto: Path | None) -> str:
    """Data URI de la foto; se calcula una vez por proceso (se reintenta cada diapositiva varias veces)."""
    if foto is None:
        return ""
    return "data:image/png;base64," + base64.b64encode(foto.read_bytes()).decode()


def _lleva_panel(d: Diapositiva, con_foto: bool) -> bool:
    """El panel de pasos solo existe en el diseño con foto; sin ella manda el visual (y en el reel los
    subtítulos ocupan esa franja)."""
    return bool(d.puntos or d.texto) and con_foto


def _alturas_foto(d: Diapositiva, con_foto: bool = False) -> tuple[int, ...]:
    """Altos posibles de la figura, de mayor a menor: con panel baja un poco, y si el titular no cabe
    por encima de la cabeza se prueba una figura más pequeña antes de rendirse."""
    return (840, 780, 720) if _lleva_panel(d, con_foto) else (900, 830, 760)


def html_diapositiva(
    d: Diapositiva,
    n: int,
    total: int,
    px_punto: int = 40,
    px_titulo: int = 84,
    foto: Path | None = None,
    para_reel: bool = False,
    alto_foto: int | None = None,
    con_foto: bool = False,
) -> str:
    """HTML de una diapositiva. Por defecto lleva el visual que ilustra la idea; con `con_foto` el diseño
    antiguo (foto recortada de Paulo y panel de pasos). Con `para_reel` se omite el contador y la pista."""
    primera, ultima = n == 1, n == total
    con_panel = _lleva_panel(d, con_foto)
    cuenta = "" if para_reel else f'<div class="cuenta">{n:02d}/{total:02d}</div>'
    pista = "" if ultima or para_reel else '<div class="pista">Desliza →</div>'
    ante = f'<div class="ante">{escape(d.antetitulo.upper())}</div>' if d.antetitulo else ""
    acento = f'<span class="acento">{escape(d.acento)}</span>' if d.acento else ""
    if not con_panel:
        items = ""
    elif d.puntos:
        items = "".join(
            f'<div class="punto"><b>{i}.</b><span>{escape(p)}</span></div>'
            for i, p in enumerate(d.puntos, 1)
        )
    else:
        items = f'<div class="punto"><span>{escape(d.texto)}</span></div>' if d.texto else ""
    panel = f'<div class="panel" id="panel">{items}</div>' if con_panel else ""
    visual = None if con_foto else visual_de(d)
    grafico = html_visual(visual, px_punto - 2) if visual else ""
    # Con panel la figura baja y se alterna de lado; sin panel (portada y cierre) manda la foto.
    lado = "left:-60px" if n % 2 else "right:-60px"
    alto_foto = alto_foto or _alturas_foto(d, con_foto)[0]
    img = (
        f'<img class="foto" alt="" src="{_foto_uri(foto)}" style="height:{alto_foto}px;{lado}">'
        if foto and con_foto
        else ""
    )
    titulo_px = round(px_titulo * 1.12) if primera else px_titulo
    return f"""<!doctype html><html lang="es"><meta charset="utf-8"><style>
*{{box-sizing:border-box;margin:0}}
body{{width:{ANCHO}px;height:{ALTO}px;color:{marca.TEXTO};font-family:{marca.FUENTE};position:relative;
overflow:hidden;background:radial-gradient(circle at 80% 38%,{marca.VIOLETA}99,transparent 55%),
radial-gradient(circle at 5% 100%,{marca.MAGENTA}55,transparent 50%),{marca.FONDO}}}
.cabecera{{position:absolute;left:70px;right:70px;top:56px;display:flex;justify-content:space-between;align-items:center;z-index:5}}
.cabecera img{{height:56px}}
.cuenta{{font-size:32px;color:{marca.TEXTO_SUAVE};letter-spacing:2px}}
.foto{{position:absolute;bottom:0;filter:drop-shadow(0 0 30px #0009);z-index:1;
-webkit-mask-image:linear-gradient(to right,transparent,#000 9%,#000 91%,transparent)}}
.cabeza{{position:absolute;left:70px;right:70px;top:150px;z-index:3}}
.ante{{font-size:34px;font-weight:800;letter-spacing:4px;color:{marca.TEXTO};margin-bottom:18px}}
h1{{font-size:{titulo_px}px;line-height:1.03;font-weight:900;letter-spacing:-2px;text-shadow:0 4px 18px #0008;overflow-wrap:anywhere}}
.acento{{display:block;color:{marca.MAGENTA}}}
.panel{{position:absolute;left:60px;right:60px;bottom:96px;z-index:4;padding:34px 40px;border-radius:32px;
background:#0a0614b8;backdrop-filter:blur(14px);border:2px solid #ffffff26;display:flex;flex-direction:column;gap:22px;max-height:430px}}
.punto{{display:flex;gap:18px;font-size:{px_punto}px;line-height:1.22;color:#fff;overflow-wrap:anywhere}}
.punto b{{color:{marca.MAGENTA};min-width:46px}}
.pie{{position:absolute;left:70px;right:70px;bottom:40px;z-index:5;display:flex;justify-content:space-between;
font-size:32px;color:{marca.TEXTO_SUAVE}}}
.pista{{color:{marca.MAGENTA};font-weight:700}}
{CSS_VISUAL}</style><body>
<div class="cabecera"><img src="{_logo()}" alt="CodeIA">{cuenta}</div>
<div class="cabeza" id="cabeza">{ante}<h1>{escape(d.titulo)}{acento}</h1></div>
{img}{panel}{grafico}
<div class="pie"><span>{marca.WEB}</span>{pista}</div>
</body></html>"""


def _cabe(page: Page, limite: int) -> bool:
    """El titular acaba antes de donde empieza la cara, no se sale por los lados y el panel no desborda."""
    return page.evaluate(
        "(limite) => { const c = document.getElementById('cabeza'); const p = document.getElementById('panel'); const v = document.getElementById('visual');"
        " return c.getBoundingClientRect().bottom <= limite && c.scrollWidth <= c.clientWidth + 1"
        " && (!p || p.scrollHeight <= p.clientHeight + 1)"
        " && (!v || (v.firstElementChild.getBoundingClientRect().height <= v.clientHeight + 1 && v.scrollWidth <= v.clientWidth + 1)); }",
        limite,
    )


def _fotos(semilla: str) -> tuple[Path | None, Path | None]:
    """(portada, interior): la foto con sorpresa para la portada y una seria para el resto.
    Sin catálogo de fotos se renderiza sin ellas, no se cae."""
    try:
        return foto_para("sorpresa", semilla + "-p", uso="carrusel"), foto_para(
            "serio", semilla, uso="carrusel"
        )
    except Exception as e:  # noqa: BLE001 - la foto es decorativa: nada de lo suyo tumba el carrusel
        log.warning("Carrusel sin foto de Paulo: %s: %s", type(e).__name__, e)
        return None, None


def _ajustar(
    page: Page,
    d: Diapositiva,
    n: int,
    total: int,
    foto: Path | None,
    para_reel: bool,
    con_foto: bool = False,
) -> bool:
    """Deja la diapositiva puesta en la página con el texto más grande que quepa; False si no cabe.

    Con foto, el titular debe acabar por encima de la cabeza (lo más alto de la figura): si no cabe
    con ningún tamaño de texto se prueba una figura más pequeña."""
    for alto_foto in _alturas_foto(d, con_foto) if foto else (None,):
        limite = ALTO - alto_foto - MARGEN_CABEZA if alto_foto else LIMITE_SIN_FOTO
        for px_titulo in TAMANO_TITULO:
            for px_punto in TAMANO_PUNTO:
                page.set_content(
                    html_diapositiva(
                        d, n, total, px_punto, px_titulo, foto, para_reel, alto_foto, con_foto
                    )
                )
                if _cabe(page, limite):
                    return True
    return False


def _variantes(d: Diapositiva, n: int, total: int, con_foto: bool = False) -> list[Diapositiva]:
    """Versiones de la diapositiva de la más completa a la más simple. En el reel, si el visual del modelo
    no cabe se prueba la lista de respaldo y, si tampoco, solo el titular: una diapositiva floja no
    debe hacer que todo el reel vuelva a las diapositivas con foto y panel."""
    if con_foto:
        return [d]
    portada_o_cierre = n in (1, total)  # llevan solo el titular; el prompt no les pide visual
    sin_visual = d.model_copy(update={"visual": None})
    solo_titular = d.model_copy(update={"visual": None, "puntos": [], "texto": ""})
    variantes = [sin_visual] if portada_o_cierre else [d, sin_visual]
    return [*variantes, solo_titular]


def renderizar(
    carrusel: Carrusel,
    destino: Path,
    para_reel: bool = False,
    semilla: str = "",
    con_foto: bool = False,
) -> list[Path]:
    """Escribe slide-01.png, slide-02.png... en `destino` y devuelve sus rutas."""
    destino.mkdir(parents=True, exist_ok=True)
    total = len(carrusel.diapositivas)
    # Sin foto (lo normal) la imagen de cada diapositiva es su visual.
    portada, interior = _fotos(semilla or destino.parent.name) if con_foto else (None, None)
    rutas: list[Path] = []
    with sync_playwright() as p:
        navegador = p.chromium.launch()
        try:
            page = navegador.new_page(viewport={"width": ANCHO, "height": ALTO})
            for n, d in enumerate(carrusel.diapositivas, 1):
                foto = portada if n == 1 else interior
                for i, variante in enumerate(_variantes(d, n, total, con_foto)):
                    if _ajustar(page, variante, n, total, foto, para_reel, con_foto):
                        if i and variante.visual is None and d.visual:
                            log.warning(
                                "Diapositiva %d del reel: el visual no cabe, se simplifica", n
                            )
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
