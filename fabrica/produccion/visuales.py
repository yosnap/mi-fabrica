"""Dibuja el visual de una diapositiva del carrusel: ventana de código, chat, antes y después, cifra,
lista con vistos o pasos numerados.

Es lo que da variedad al carrusel: cada tipo es una plantilla distinta con la marca CodeIA en claro.
Todo el texto sale escapado y el visual va en el flujo de la diapositiva, así la comprobación de
calidad detecta si el conjunto desborda.
"""

import re
from html import escape

from fabrica import marca
from fabrica.estaciones.carrusel import Diapositiva, Visual

TINTA = "#170b2b"
TINTA_SUAVE = "#5b5270"
ROJO = "#e0234e"
VERDE = "#0f9d63"
_VISTO = (
    '<svg viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="4" stroke-linecap="round" '
    'stroke-linejoin="round"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg>'
)

CSS = f"""
.visual{{display:flex;flex-direction:column;min-width:0}}
.carta{{border-radius:40px;background:#fffffff0;border:2px solid {TINTA}1f;box-shadow:0 30px 90px #5a00ff26}}
.ventana{{border-radius:32px;background:{TINTA};overflow:hidden;box-shadow:0 30px 90px #5a00ff40}}
.barra{{display:flex;align-items:center;gap:12px;padding:20px 28px;background:#ffffff14;font-size:28px;color:#cfc9dd}}
.barra i{{width:18px;height:18px;border-radius:50%;background:#ffffff40;display:block}}
.barra i:nth-child(1){{background:{marca.MAGENTA}}}.barra span{{margin-left:10px}}
.codigo{{padding:30px 34px 36px;display:flex;flex-direction:column;gap:10px;
font-family:ui-monospace,Menlo,monospace;color:#fff;line-height:1.3;overflow-wrap:anywhere}}
.nota{{color:#a79fc0}}.mas{{color:#5fe0a8}}.menos{{color:#ff7d95}}
.chat{{display:flex;flex-direction:column;gap:22px}}
.burbuja{{max-width:88%;padding:.6em .75em;border-radius:40px;line-height:1.2;font-weight:600;overflow-wrap:anywhere}}
.burbuja.yo{{align-self:flex-end;background:linear-gradient(135deg,{marca.VIOLETA},{marca.MAGENTA});color:#fff;
border-bottom-right-radius:10px}}
.burbuja.ia{{align-self:flex-start;background:#fff;border:2px solid {TINTA}1f;border-bottom-left-radius:10px;
box-shadow:0 20px 60px #5a00ff1f}}
.cifra{{text-align:center}}
.cifra b{{display:block;line-height:1.05;font-weight:900;letter-spacing:-.03em;padding:0 30px;white-space:nowrap;
background:linear-gradient(135deg,{marca.VIOLETA},{marca.MAGENTA});-webkit-background-clip:text;background-clip:text;color:transparent}}
.cifra span{{display:block;margin-top:10px;line-height:1.2;font-weight:700;color:{TINTA_SUAVE};overflow-wrap:anywhere}}
.par{{display:flex;flex-direction:column;gap:30px}}
.tarjeta{{padding:.7em .85em .8em;border-width:3px;line-height:1.18;font-weight:700;overflow-wrap:anywhere}}
.tarjeta small{{display:block;font-size:28px;font-weight:900;letter-spacing:4px;margin-bottom:14px}}
.tarjeta.antes{{border-color:{ROJO}}}.tarjeta.antes small{{color:{ROJO}}}
.tarjeta.despues{{border-color:{VERDE}}}.tarjeta.despues small{{color:{VERDE}}}
.lista{{padding:.5em .95em}}
.fila{{display:flex;align-items:center;gap:.6em;font-weight:650;line-height:1.15;padding:.55em 0;
border-top:2px solid {TINTA}14;overflow-wrap:anywhere}}
.fila:first-child{{border-top:0}}
.visto{{flex:none;width:1.25em;height:1.25em;border-radius:50%;background:{VERDE};display:flex;align-items:center;
justify-content:center}}
.visto svg{{width:58%;height:58%}}
.paso{{display:flex;align-items:center;gap:.7em;font-weight:800;line-height:1.12;letter-spacing:-.02em;position:relative;
padding-bottom:.75em;overflow-wrap:anywhere}}
.paso:last-child{{padding-bottom:0}}
.paso:not(:last-child)::after{{content:"";position:absolute;left:calc(1.05em - 2px);top:2.2em;bottom:4px;width:4px;
border-radius:2px;background:{TINTA}22}}
.paso>b{{flex:none;width:2.1em;height:2.1em;border-radius:50%;display:flex;align-items:center;justify-content:center;
font-weight:900;background:#fff;border:4px solid {marca.MAGENTA};color:{marca.MAGENTA}}}
.paso small{{display:block;font-size:28px;font-weight:800;letter-spacing:3px;color:{marca.MAGENTA};margin-bottom:4px}}
"""


def visual_de(d: Diapositiva) -> Visual | None:
    """Visual que se dibuja en la diapositiva."""
    return d.visual_dibujado()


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
    return (
        f'<div class="ventana">{barra}<div class="codigo" style="font-size:{round(px * 0.82)}px">'
        f"{lineas}</div></div>"
    )


# El modelo a veces escribe quién habla o una marca delante de la línea; la plantilla ya lo enseña.
_HABLA = re.compile(
    r"^\s*(TÚ|TU|YO|USUARIO|PERSONA|AGENTE|IA|CLAUDE|ASISTENTE)\s*:\s*", re.IGNORECASE
)
_PERSONA = {"tú", "tu", "yo", "usuario", "persona"}
_VEREDICTO = re.compile(r"^\s*(MAL|BIEN|ANTES|DESPUÉS|DESPUES|SÍ|SI|NO)\s*:\s*", re.IGNORECASE)
# Solo cuentan como marca si las sigue un espacio: «-30 %», «2.000 euros» o «*clave*» son texto.
_VINETA = re.compile(r"^\s*[✓✔☑✅•·▪◦*–—-]+\s+")
_NUMERO_INICIAL = re.compile(r"^\s*\d{1,2}[.)\-:]\s+")


def sin_marca(texto: str, numero: bool = True) -> str:
    """El texto sin la viñeta o la numeración que el modelo pone delante; si no queda nada, tal cual."""
    limpio = _VINETA.sub("", texto)
    if numero:
        limpio = _NUMERO_INICIAL.sub("", limpio)
    return limpio if limpio.strip() else texto


def _chat(v: Visual, px: int) -> str:
    burbujas = ""
    persona = False
    for x in v.lineas:
        habla = _HABLA.match(x)
        # Con el nombre delante manda quién habla; sin él responde el otro, empezando por la persona.
        persona = habla.group(1).lower() in _PERSONA if habla else not persona
        burbujas += (
            f'<div class="burbuja {"yo" if persona else "ia"}">{escape(_HABLA.sub("", x))}</div>'
        )
    return f'<div class="chat" style="font-size:{px}px">{burbujas}</div>'


def _cifra(v: Visual, px: int) -> str:
    dato = escape(v.lineas[0])
    sentido = escape(v.lineas[1]) if len(v.lineas) > 1 else ""
    # Un dato corto («3») se ve enorme; uno largo («200.000») baja para caber en una línea.
    grande = round(px * (7.5 if len(v.lineas[0]) <= 3 else 3.6))
    return (
        f'<div class="cifra"><b style="font-size:{grande}px">{dato}</b>'
        f'<span style="font-size:{px}px">{sentido}</span></div>'
    )


def _antes_despues(v: Visual, px: int) -> str:
    antes, despues = (v.lineas + ["", ""])[:2]
    return (
        f'<div class="par" style="font-size:{px}px">'
        f'<div class="carta tarjeta antes"><small>ANTES</small>{escape(_VEREDICTO.sub("", antes))}</div>'
        f'<div class="carta tarjeta despues"><small>DESPUÉS</small>{escape(_VEREDICTO.sub("", despues))}</div></div>'
    )


# «AGENTE: saca la lista»: quién hace el paso, como etiqueta encima.
_QUIEN = re.compile(r"^([A-ZÁÉÍÓÚÑ][A-ZÁÉÍÓÚÑ ]{1,13}):\s+(.+)$")


def _lista(v: Visual, px: int) -> str:
    filas = "".join(
        f'<div class="fila"><div class="visto">{_VISTO}</div><div>{escape(sin_marca(x, numero=False))}</div></div>'
        for x in v.lineas
    )
    return f'<div class="carta lista" style="font-size:{px}px">{filas}</div>'


def _pasos(v: Visual, px: int) -> str:
    pasos = ""
    for i, x in enumerate(v.lineas, 1):
        # El modelo a veces ya numera las líneas; los pasos ponen su propio número.
        texto = sin_marca(x)
        quien = _QUIEN.match(texto)
        etiqueta = f"<small>{escape(quien.group(1))}</small>" if quien else ""
        pasos += (
            f'<div class="paso"><b>{i}</b><div>{etiqueta}'
            f"{escape(quien.group(2) if quien else texto)}</div></div>"
        )
    return f'<div class="pasos" style="font-size:{px}px">{pasos}</div>'


_DIBUJOS = {
    "codigo": _codigo,
    "chat": _chat,
    "cifra": _cifra,
    "antes_despues": _antes_despues,
    "lista": _lista,
    "pasos": _pasos,
}


def html_visual(v: Visual, px: int) -> str:
    """Contenedor `#visual` con el gráfico dentro; `px` es el tamaño base del texto."""
    return f'<div class="visual" id="visual">{_DIBUJOS[v.tipo](v, px)}</div>'
