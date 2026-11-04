"""Renderiza miniaturas de YouTube (1280x720) con dos estilos y comprueba que se leen a 320 px de ancho.

Composición: primero se ajusta el texto a su hueco; después la foto se escala para que la cabeza tenga
siempre un tamaño parecido y para que la figura entera (brazos incluidos) quepa a la derecha del texto.
Texto y foto no se solapan. Si la letra no llega a TEXTO_MIN_A_320 px a 320 px de ancho, falla.
"""

import base64
import io
from html import escape
from pathlib import Path

from PIL import Image
from playwright.sync_api import Page, sync_playwright

from fabrica import marca
from fabrica.estaciones.miniatura import Variante
from fabrica.produccion.fotos import ancho_cabeza, toca_borde

ANCHO, ALTO = 1280, 720
FACTOR_320 = 320 / ANCHO
TEXTO_MIN_A_320 = 24  # px de letra a 320 px de ancho: se lee en el móvil
TAMANOS = (170, 150, 132, 116, round(TEXTO_MIN_A_320 / FACTOR_320))  # el último es el mínimo
ANCHOS_TEXTO = (600, 680)  # anchos del bloque de texto que se prueban, de menor a mayor
ALTO_TEXTO = 520
CABEZA_TARJETA = 210  # dentro de un marco la cara parece mayor, así que se pide menos
CABEZA_OBJETIVO = 265  # ancho de la cabeza en la miniatura; evita caras enormes
FOTO_ANCHO = (420, 700)  # ancho mínimo y máximo que puede ocupar la foto
MARGEN_TEXTO_FOTO = 34
MARGEN_SUPERIOR = 40
TARJETA = (620, 690)  # marco para fotos con miembros cortados por su encuadre original
DIFUMINADO_LATERAL = 22  # % del ancho que se difumina a cada lado: el panel no tiene contorno duro
MARGEN_TARJETA = 36  # separación entre el marco y el borde derecho del lienzo

ESTILOS = ("oscuro", "color")


def _logo() -> str:
    return "data:image/png;base64," + base64.b64encode(marca.LOGO.read_bytes()).decode()


def _texto_html(v: Variante) -> str:
    palabras = []
    for p in v.texto.split():
        limpia = p.strip(".,;:!?¡¿").lower()
        clase = ' class="acento"' if limpia == v.resaltar.strip(".,;:!?¡¿").lower() else ""
        palabras.append(f"<span{clase}>{escape(p.upper())}</span>")
    return " ".join(palabras)


def _geometria_foto(foto: Path, texto_derecha: float) -> dict:
    """Tamaño y posición de la foto: cabeza de tamaño fijo y a la derecha del texto.

    Si la figura toca el borde de su foto (miembros cortados), se enmarca en una tarjeta: el marco
    corta los brazos a la vista, como un retrato, en vez de dejar un corte que parece un error.
    """
    im = Image.open(foto).convert("RGBA")
    ancho_libre = ANCHO - texto_derecha - MARGEN_TEXTO_FOTO
    maximo = min(ancho_libre, FOTO_ANCHO[1])
    cabeza = CABEZA_OBJETIVO / ancho_cabeza(im)
    if toca_borde(im):
        tw, th = min(TARJETA[0], round(maximo) - MARGEN_TARJETA), TARJETA[1]
        en_marco = CABEZA_TARJETA / ancho_cabeza(im)
        w, h = round(im.width * en_marco), round(im.height * en_marco)
        return {
            "tarjeta": True,
            "caja": (
                ANCHO - tw - MARGEN_TARJETA,
                ALTO - th,
                tw,
                th,
            ),  # pegado abajo: el corte lo hace el lienzo
            "w": w,
            "h": h,
            "top": max(60, th - h),  # aire sobre la cabeza; si es baja, apoyada abajo
            "im": im.resize((w, h), Image.LANCZOS),
        }
    escala = min(cabeza, maximo / im.width)
    w, h = round(im.width * escala), round(im.height * escala)
    return {
        "tarjeta": False,
        "w": w,
        "h": h,
        "left": ANCHO - w,
        "top": max(MARGEN_SUPERIOR, ALTO - h),  # figura baja: apoyada abajo; alta: cabeza arriba
        "im": im.resize((w, h), Image.LANCZOS),
    }


def _foto_html(g: dict | None) -> str:
    if g is None:
        return ""
    buffer = io.BytesIO()
    g["im"].save(buffer, "PNG")
    src = "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode()
    if not g["tarjeta"]:
        return (
            f'<img class="foto" alt="" style="left:{g["left"]}px;top:{g["top"]}px;'
            f'width:{g["w"]}px;height:{g["h"]}px" src="{src}">'
        )
    x, y, w, h = g["caja"]
    return (
        f'<div class="tarjeta" style="left:{x}px;top:{y}px;width:{w}px;height:{h}px">'
        f'<img alt="" style="position:absolute;left:50%;margin-left:{-g["w"] // 2}px;'
        f'top:{g["top"]}px;width:{g["w"]}px;height:{g["h"]}px" src="{src}"></div>'
    )


def html_miniatura(
    v: Variante, estilo: str, px: int, foto: dict | None = None, ancho_texto: int = ANCHOS_TEXTO[0]
) -> str:
    if estilo == "oscuro":
        fondo = (
            f"radial-gradient(circle at 85% 30%,{marca.VIOLETA}88,transparent 55%),"
            f"radial-gradient(circle at 10% 100%,{marca.MAGENTA}44,transparent 50%),{marca.FONDO}"
        )
        acento, sombra, caja_logo = marca.MAGENTA, "none", ""
    else:
        fondo = f"linear-gradient(120deg,{marca.VIOLETA},{marca.MAGENTA})"
        acento, sombra = "#fff04a", "0 6px 0 #0006"
        # Sobre el degradado el logo no se ve: va en una pastilla oscura.
        caja_logo = "background:#0a0614;padding:10px 18px;border-radius:14px;height:74px"
    return f"""<!doctype html><html lang="es"><meta charset="utf-8"><style>
*{{box-sizing:border-box;margin:0}}
body{{width:{ANCHO}px;height:{ALTO}px;background:{fondo};font-family:{marca.FUENTE};
position:relative;overflow:hidden}}
img.logo{{position:absolute;left:56px;top:44px;height:54px;{caja_logo}}}
.foto{{position:absolute;filter:drop-shadow(0 0 28px #0008)}}
.tarjeta{{position:absolute;overflow:hidden;
background:radial-gradient(ellipse closest-side at 50% 50%,{marca.VIOLETA}cc,{marca.VIOLETA}00 100%);
-webkit-mask-image:linear-gradient(to right,transparent,#000 {DIFUMINADO_LATERAL}%,#000 {100 - DIFUMINADO_LATERAL}%,transparent);
mask-image:linear-gradient(to right,transparent,#000 {DIFUMINADO_LATERAL}%,#000 {100 - DIFUMINADO_LATERAL}%,transparent)}}
.texto{{position:absolute;left:56px;top:130px;width:{ancho_texto}px;max-height:{ALTO_TEXTO}px;
font-size:{px}px;line-height:1.02;font-weight:900;color:#fff;letter-spacing:-2px;
text-shadow:{sombra}}}
.acento{{color:{acento}}}
</style><body>
<img class="logo" src="{_logo()}" alt="">
<div class="texto" id="texto">{_texto_html(v)}</div>
{_foto_html(foto)}
</body></html>"""


def _medir_texto(page: Page, ancho_texto: int) -> tuple[bool, float]:
    """(cabe en su hueco, borde derecho real del texto)."""
    cabe, derecha = page.evaluate(
        "([w, h]) => { const t = document.getElementById('texto');"
        " const r = document.createRange(); r.selectNodeContents(t);"
        " return [t.scrollWidth <= w + 1 && t.scrollHeight <= h + 1, r.getBoundingClientRect().right]; }",
        [ancho_texto, ALTO_TEXTO],
    )
    return cabe, derecha


def renderizar(v: Variante, foto: Path, estilo: str, destino: Path) -> Path:
    """Escribe la miniatura en `destino` y devuelve su ruta."""
    if estilo not in ESTILOS:
        raise ValueError(f"Estilo desconocido: {estilo}")
    destino.parent.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        navegador = p.chromium.launch()
        page = navegador.new_page(viewport={"width": ANCHO, "height": ALTO})
        for ancho_texto in ANCHOS_TEXTO:
            for px in TAMANOS:
                page.set_content(html_miniatura(v, estilo, px, None, ancho_texto))
                cabe, derecha = _medir_texto(page, ancho_texto)
                if not cabe or ANCHO - derecha - MARGEN_TEXTO_FOTO < FOTO_ANCHO[0]:
                    continue  # no cabe, o no deja sitio a la foto: se prueba con letra menor
                geometria = _geometria_foto(foto, derecha)
                page.set_content(html_miniatura(v, estilo, px, geometria, ancho_texto))
                page.screenshot(path=destino)
                navegador.close()
                return destino
        navegador.close()
    raise RuntimeError(
        f"El texto {v.texto!r} no cabe con letra legible a 320 px dejando sitio a la foto"
    )


def version_320(ruta: Path) -> Path:
    """Copia reducida a 320 px de ancho, para revisar a ojo cómo se ve en el móvil."""
    im = Image.open(ruta)
    salida = ruta.with_name(ruta.stem + "-320.png")
    im.resize((320, round(320 * ALTO / ANCHO))).save(salida)
    return salida
