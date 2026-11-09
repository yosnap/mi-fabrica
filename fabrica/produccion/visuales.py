"""Dibuja el visual de una diapositiva del reel (ventana de código, chat, antes y después, cifra o lista).

Sustituye a la foto: ilustra lo que dice la voz con la marca CodeIA. Todo el texto sale escapado y el
contenedor tiene alto fijo, así la comprobación de calidad detecta si el contenido desborda.
"""

import re
from html import escape

from fabrica import marca
from fabrica.estaciones.carrusel import Diapositiva, Visual

# Zona vertical del visual en la diapositiva de 1080x1350: debajo del titular y por encima de los
# subtítulos del reel; `test_visuales` comprueba que no llegan a pisarlos.
VISUAL_TOP = 590
VISUAL_ALTO = 330

ROJO = "#ff5c7a"
VERDE = "#3ddc97"

CSS = f"""
.visual{{position:absolute;left:70px;right:100px;top:{VISUAL_TOP}px;height:{VISUAL_ALTO}px;z-index:3;overflow:hidden;
display:flex;flex-direction:column;justify-content:center}}
.visual>*{{flex-shrink:0}}
.ventana{{border-radius:28px;background:#0a0614d9;border:2px solid #ffffff2e;overflow:hidden;
box-shadow:0 0 60px {marca.VIOLETA}66}}
.barra{{display:flex;align-items:center;gap:12px;padding:16px 24px;background:#ffffff14;font-size:26px;color:{marca.TEXTO_SUAVE}}}
.barra i{{width:16px;height:16px;border-radius:50%;background:#ffffff40;display:block}}
.barra i:nth-child(1){{background:{marca.MAGENTA}}}.barra span{{margin-left:10px}}
.cuerpo{{padding:20px 28px;display:flex;flex-direction:column;gap:6px;
font-family:ui-monospace,Menlo,monospace;color:#fff;line-height:1.25;overflow-wrap:anywhere}}
.nota{{color:{marca.TEXTO_SUAVE}}}.mas{{color:{VERDE}}}.menos{{color:{ROJO}}}
.chat{{display:flex;flex-direction:column;gap:14px}}
.burbuja{{max-width:86%;padding:16px 24px;border-radius:26px;line-height:1.2;color:#fff;overflow-wrap:anywhere}}
.burbuja.yo{{align-self:flex-end;background:{marca.VIOLETA};border-bottom-right-radius:8px}}
.burbuja.ia{{align-self:flex-start;background:#ffffff1f;border:2px solid #ffffff26;border-bottom-left-radius:8px}}
.cifra{{text-align:center;color:#fff}}
.cifra b{{display:block;line-height:1;font-weight:900;color:{marca.MAGENTA};letter-spacing:-3px;
text-shadow:0 0 40px {marca.MAGENTA}66;overflow-wrap:anywhere}}
.cifra span{{display:block;margin-top:14px;line-height:1.2;overflow-wrap:anywhere}}
.par{{display:flex;flex-direction:column;gap:16px}}
.tarjeta{{padding:20px 28px;border-radius:26px;background:#0a0614d9;border:2px solid;line-height:1.2;color:#fff;overflow-wrap:anywhere}}
.tarjeta small{{display:block;font-size:24px;font-weight:800;letter-spacing:3px;margin-bottom:6px}}
.tarjeta.antes{{border-color:{ROJO}}}.tarjeta.antes small{{color:{ROJO}}}
.tarjeta.despues{{border-color:{VERDE}}}.tarjeta.despues small{{color:{VERDE}}}
.lista{{padding:24px 30px;border-radius:28px;background:#0a0614d9;border:2px solid #ffffff2e;display:flex;flex-direction:column;
gap:14px;line-height:1.2;color:#fff;overflow-wrap:anywhere}}
.lista div{{display:flex;gap:16px}}.lista b{{color:{marca.MAGENTA};min-width:40px}}
"""


def visual_de(d: Diapositiva) -> Visual | None:
    """Visual que se dibuja: el que pidió el modelo o, si no hay, uno de lista con los pasos o el texto."""
    if d.visual and d.visual.lineas:
        return d.visual
    lineas = d.puntos or ([d.texto] if d.texto else [])
    return Visual(tipo="lista", lineas=lineas) if lineas else None


def _clase_codigo(linea: str) -> str:
    if linea.startswith(("#", "//")):
        return "nota"
    if linea.startswith("+"):
        return "mas"
    if linea.startswith("-"):
        return "menos"
    return ""


def _codigo(v: Visual, px: int) -> str:
    lineas = "".join(f'<div class="{_clase_codigo(x)}">{escape(x)}</div>' for x in v.lineas)
    barra = f'<div class="barra"><i></i><i></i><i></i><span>{escape(v.etiqueta)}</span></div>'
    return f'<div class="ventana">{barra}<div class="cuerpo" style="font-size:{px}px">{lineas}</div></div>'


def _chat(v: Visual, px: int) -> str:
    burbujas = "".join(
        f'<div class="burbuja {"yo" if i % 2 == 0 else "ia"}">{escape(x)}</div>'
        for i, x in enumerate(v.lineas)
    )
    return f'<div class="chat" style="font-size:{px}px">{burbujas}</div>'


def _cifra(v: Visual, px: int) -> str:
    dato = escape(v.lineas[0])
    sentido = escape(v.lineas[1]) if len(v.lineas) > 1 else ""
    grande = round(px * 3.9)  # baja con el resto del texto si hace falta
    return (
        f'<div class="cifra"><b style="font-size:{grande}px">{dato}</b>'
        f'<span style="font-size:{px}px">{sentido}</span></div>'
    )


def _antes_despues(v: Visual, px: int) -> str:
    antes, despues = (v.lineas + ["", ""])[:2]
    return (
        f'<div class="par" style="font-size:{px}px">'
        f'<div class="tarjeta antes"><small>ANTES</small>{escape(antes)}</div>'
        f'<div class="tarjeta despues"><small>DESPUÉS</small>{escape(despues)}</div></div>'
    )


_NUMERO_INICIAL = re.compile(r"^\s*\d+\s*[.)\-:]\s*")


def _lista(v: Visual, px: int) -> str:
    numerar = len(v.lineas) > 1
    # El modelo a veces ya numera las líneas; la lista pone su propio número.
    items = "".join(
        f"<div>{f'<b>{i}.</b>' if numerar else ''}<span>{escape(_NUMERO_INICIAL.sub('', x))}</span></div>"
        for i, x in enumerate(v.lineas, 1)
    )
    return f'<div class="lista" style="font-size:{px}px">{items}</div>'


_DIBUJOS = {
    "codigo": _codigo,
    "chat": _chat,
    "cifra": _cifra,
    "antes_despues": _antes_despues,
    "lista": _lista,
}


def html_visual(v: Visual, px: int) -> str:
    """Contenedor `#visual` con el gráfico dentro; `px` es el tamaño base del texto."""
    return f'<div class="visual" id="visual">{_DIBUJOS[v.tipo](v, px)}</div>'
