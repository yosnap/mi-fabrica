"""Renderiza un carrusel a PNG (1080x1350, formato vertical de Instagram y LinkedIn) con la marca CodeIA.

Comprobación de calidad: si el texto no cabe se reduce el cuerpo hasta un mínimo legible; si ni
así cabe, falla en vez de entregar una imagen cortada.
"""

import base64
import hashlib
import logging
from html import escape
from pathlib import Path

from PIL import Image
from playwright.sync_api import Page, sync_playwright

from fabrica import marca
from fabrica.estaciones.carrusel import Carrusel, Diapositiva
from fabrica.produccion.fotos import foto_para

log = logging.getLogger("fabrica.carrusel_png")

ANCHO, ALTO = 1080, 1350
LIMITE_TITULAR = 560  # px desde arriba: más abajo empieza la cara
TAMANO_TITULO = (84, 76, 68, 60)  # de mayor a menor
TAMANO_PUNTO = (40, 37, 34, 32)  # 32 px sigue leyéndose en un móvil


def navegador_instalado() -> bool:
    """True si Playwright encuentra su Chromium; si no, hay que instalarlo."""
    with sync_playwright() as p:
        return Path(p.chromium.executable_path).exists()


def _logo() -> str:
    return "data:image/png;base64," + base64.b64encode(marca.LOGO.read_bytes()).decode()


def _foto_uri(foto: Path | None) -> str:
    if foto is None:
        return ""
    return "data:image/png;base64," + base64.b64encode(foto.read_bytes()).decode()


def html_diapositiva(
    d: Diapositiva,
    n: int,
    total: int,
    px_punto: int = 40,
    px_titulo: int = 84,
    foto: Path | None = None,
    para_reel: bool = False,
) -> str:
    """HTML de una diapositiva con la foto de Paulo detrás. Con `para_reel` se omite el contador y la pista."""
    primera, ultima = n == 1, n == total
    con_panel = bool(d.puntos or d.texto)
    cuenta = "" if para_reel else f'<div class="cuenta">{n:02d}/{total:02d}</div>'
    pista = "" if ultima or para_reel else '<div class="pista">Desliza →</div>'
    ante = f'<div class="ante">{escape(d.antetitulo.upper())}</div>' if d.antetitulo else ""
    acento = f'<span class="acento">{escape(d.acento)}</span>' if d.acento else ""
    if d.puntos:
        items = "".join(
            f'<div class="punto"><b>{i}.</b><span>{escape(p)}</span></div>'
            for i, p in enumerate(d.puntos, 1)
        )
    else:
        items = f'<div class="punto"><span>{escape(d.texto)}</span></div>' if d.texto else ""
    panel = f'<div class="panel" id="panel">{items}</div>' if con_panel else ""
    # Con panel la figura baja y se alterna de lado; sin panel (portada y cierre) manda la foto.
    lado = "left:-60px" if n % 2 else "right:-60px"
    alto_foto = 900 if not con_panel else 840
    img = (
        f'<img class="foto" alt="" src="{_foto_uri(foto)}" style="height:{alto_foto}px;{lado}">'
        if foto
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
h1{{font-size:{titulo_px}px;line-height:1.03;font-weight:900;letter-spacing:-2px;text-shadow:0 4px 18px #0008}}
.acento{{display:block;color:{marca.MAGENTA}}}
.panel{{position:absolute;left:60px;right:60px;bottom:96px;z-index:4;padding:34px 40px;border-radius:32px;
background:#0a0614b8;backdrop-filter:blur(14px);border:2px solid #ffffff26;display:flex;flex-direction:column;gap:22px;max-height:430px}}
.punto{{display:flex;gap:18px;font-size:{px_punto}px;line-height:1.22;color:#fff}}
.punto b{{color:{marca.MAGENTA};min-width:46px}}
.pie{{position:absolute;left:70px;right:70px;bottom:40px;z-index:5;display:flex;justify-content:space-between;
font-size:32px;color:{marca.TEXTO_SUAVE}}}
.pista{{color:{marca.MAGENTA};font-weight:700}}
</style><body>
<div class="cabecera"><img src="{_logo()}" alt="CodeIA">{cuenta}</div>
<div class="cabeza" id="cabeza">{ante}<h1>{escape(d.titulo)}{acento}</h1></div>
{img}{panel}
<div class="pie"><span>{marca.WEB}</span>{pista}</div>
</body></html>"""


def _cabe(page: Page) -> bool:
    """El titular acaba antes de donde empieza la cara y el panel no desborda su caja."""
    return page.evaluate(
        "(limite) => { const c = document.getElementById('cabeza'); const p = document.getElementById('panel');"
        " return c.getBoundingClientRect().bottom <= limite"
        " && (!p || p.scrollHeight <= p.clientHeight + 1); }",
        LIMITE_TITULAR,
    )


def _fotos(semilla: str) -> tuple[Path | None, Path | None]:
    """(portada, interior): la foto con sorpresa para la portada y una seria para el resto.
    Sin catálogo de fotos se renderiza sin ellas, no se cae."""
    try:
        return foto_para("sorpresa", semilla + "-p", uso="carrusel"), foto_para(
            "serio", semilla, uso="carrusel"
        )
    except (RuntimeError, OSError) as e:
        log.warning("Carrusel sin foto de Paulo: %s", e)
        return None, None


def renderizar(
    carrusel: Carrusel, destino: Path, para_reel: bool = False, semilla: str = ""
) -> list[Path]:
    """Escribe slide-01.png, slide-02.png... en `destino` y devuelve sus rutas."""
    destino.mkdir(parents=True, exist_ok=True)
    total = len(carrusel.diapositivas)
    portada, interior = _fotos(semilla or destino.parent.name)
    rutas: list[Path] = []
    with sync_playwright() as p:
        navegador = p.chromium.launch()
        page = navegador.new_page(viewport={"width": ANCHO, "height": ALTO})
        for n, d in enumerate(carrusel.diapositivas, 1):
            foto = portada if n == 1 else interior
            for px_titulo in TAMANO_TITULO:
                for px_punto in TAMANO_PUNTO:
                    page.set_content(
                        html_diapositiva(d, n, total, px_punto, px_titulo, foto, para_reel)
                    )
                    if _cabe(page):
                        break
                else:
                    continue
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
