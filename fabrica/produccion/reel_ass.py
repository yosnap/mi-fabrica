"""Subtítulos karaoke del reel en formato ASS: la palabra que suena se resalta en magenta.

Al abrir lleva una tarjeta de título a pantalla completa que se funde cuando acaba el gancho.
"""

import re
import textwrap

from fabrica.produccion.zona_segura import (
    ALTO,
    ANCHO,
    MARGEN_DERECHO,
    MARGEN_INFERIOR,
    MARGEN_IZQUIERDO,
)
from fabrica.voz.elevenlabs import Palabra

TAMANO_LETRA = 78
# Los subtítulos suben 120 px sobre el límite de la zona segura para no pisar el pie de la diapositiva.
MARGEN_SUBTITULOS = MARGEN_INFERIOR + 120
CARACTERES_POR_LINEA = 20
LINEAS_MAX = 2
# ASS usa &HAABBGGRR. Magenta de marca #ff008c para lo cantado y blanco para lo pendiente.
_MAGENTA = "&H008C00FF"
_BLANCO = "&H00FFFFFF"
_CONTORNO = "&H0014060A"  # fondo de marca #0a0614 (ASS es azul-verde-rojo)
_VIOLETA = "&H00FF00AE"
TAMANO_TITULO = 110
CARACTERES_TITULO = 13
TITULO_MIN_S, TITULO_MAX_S = 2.5, 6.0

# Tema claro (shorts explicativos): lo pendiente en tinta oscura, lo cantado en magenta y contorno claro.
_TINTA = "&H0030100A"  # #1a1030 en ASS (azul-verde-rojo)
_CONTORNO_CLARO = "&H00FFF8FB"  # #fbf8ff


def _cabecera(claro: bool) -> str:
    pendiente, contorno = (_TINTA, _CONTORNO_CLARO) if claro else (_BLANCO, _CONTORNO)
    return CABECERA.replace(_BLANCO, pendiente).replace(_CONTORNO, contorno)


CABECERA = f"""\
[Script Info]
ScriptType: v4.00+
PlayResX: {ANCHO}
PlayResY: {ALTO}
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Titulo,Helvetica Neue,{TAMANO_TITULO},{_BLANCO},{_BLANCO},{_CONTORNO},&H00000000,-1,0,0,0,100,100,0,0,1,6,2,5,{MARGEN_IZQUIERDO},{MARGEN_DERECHO},0,1
Style: Karaoke,Helvetica Neue,{TAMANO_LETRA},{_MAGENTA},{_BLANCO},{_CONTORNO},&H80000000,-1,0,0,0,100,100,0,0,1,6,2,2,{MARGEN_IZQUIERDO},{MARGEN_DERECHO},{MARGEN_SUBTITULOS},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


def _tiempo(segundos: float) -> str:
    cs = round(max(segundos, 0) * 100)
    h, resto = divmod(cs, 360000)
    m, resto = divmod(resto, 6000)
    s, c = divmod(resto, 100)
    return f"{h}:{m:02d}:{s:02d}.{c:02d}"


def _paginas(palabras: list[Palabra]) -> list[list[list[Palabra]]]:
    """Reparte las palabras en pantallas de hasta LINEAS_MAX líneas de CARACTERES_POR_LINEA."""
    paginas: list[list[list[Palabra]]] = []
    lineas: list[list[Palabra]] = []
    linea: list[Palabra] = []
    for p in palabras:
        largo = sum(len(w.texto) + 1 for w in linea) + len(p.texto)
        if linea and largo > CARACTERES_POR_LINEA:
            lineas.append(linea)
            linea = []
            if len(lineas) == LINEAS_MAX:
                paginas.append(lineas)
                lineas = []
        linea.append(p)
    if linea:
        lineas.append(linea)
    if lineas:
        paginas.append(lineas)
    return paginas


def _limpia(texto: str) -> str:
    return texto.replace("{", "").replace("}", "").replace("\\", "")


def fin_del_gancho(palabras: list[Palabra]) -> float:
    """Segundo en que acaba la primera frase hablada, acotado, para retirar la tarjeta de título."""
    for p in palabras:
        if re.search(r"[.?!…]$", p.texto):
            return min(max(p.fin + 0.4, TITULO_MIN_S), TITULO_MAX_S)
    return TITULO_MIN_S


def _tarjeta(titulo: str, fin: float) -> list[str]:
    """Fondo de marca, título y barra violeta; se funde al acabar. Va por debajo de los subtítulos."""
    t0, t1 = _tiempo(0), _tiempo(fin)
    texto = "\\N".join(textwrap.wrap(_limpia(titulo), CARACTERES_TITULO, break_long_words=False))
    fade = "\\fad(0,300)"
    rect = f"m 0 0 l {ANCHO} 0 {ANCHO} {ALTO} 0 {ALTO}"
    barra = "m 450 1130 l 630 1130 630 1144 450 1144"
    return [
        f"Dialogue: 0,{t0},{t1},Titulo,,0,0,0,,{{\\an7\\pos(0,0){fade}\\1c{_CONTORNO}&\\bord0\\shad0\\p1}}{rect}",
        f"Dialogue: 1,{t0},{t1},Titulo,,0,0,0,,{{\\an5\\pos({ANCHO // 2},900){fade}}}{texto}",
        f"Dialogue: 1,{t0},{t1},Titulo,,0,0,0,,{{\\an7\\pos(0,0){fade}\\1c{_VIOLETA}&\\bord0\\shad0\\p1}}{barra}",
    ]


def generar_ass(
    palabras: list[Palabra], duracion: float, titulo: str = "", claro: bool = False
) -> str:
    """Documento ASS con una pantalla por grupo de palabras y etiquetas \\k por palabra."""
    paginas = _paginas(palabras)
    inicios = [pag[0][0].inicio for pag in paginas]
    eventos: list[str] = []
    cubiertas = 0  # páginas de subtítulos que tapa la tarjeta: repetirían el título
    if titulo.strip():
        gancho = fin_del_gancho(palabras)
        fin_tarjeta = gancho
        for i in range(len(paginas)):
            fin_pagina = inicios[i + 1] if i + 1 < len(paginas) else duracion
            if fin_pagina >= gancho - 0.05:
                # Se retira justo al empezar los subtítulos, si eso no la alarga demasiado.
                if fin_pagina <= min(gancho + 1.0, TITULO_MAX_S):
                    fin_tarjeta, cubiertas = fin_pagina, i + 1
                break
            cubiertas = i + 1
        eventos = _tarjeta(titulo, fin_tarjeta)
    for i, pagina in enumerate(paginas):
        if i < cubiertas:
            continue
        planas = [p for linea in pagina for p in linea]
        fin = inicios[i + 1] if i + 1 < len(paginas) else duracion
        partes: list[str] = []
        for linea in pagina:
            trozos = []
            for p in linea:
                siguiente = planas.index(p) + 1
                hasta = planas[siguiente].inicio if siguiente < len(planas) else p.fin
                cs = max(round((hasta - p.inicio) * 100), 1)
                trozos.append(f"{{\\k{cs}}}{_limpia(p.texto)}")
            partes.append(" ".join(trozos))
        texto = "\\N".join(partes)
        eventos.append(f"Dialogue: 2,{_tiempo(inicios[i])},{_tiempo(fin)},Karaoke,,0,0,0,,{texto}")
    return _cabecera(claro) + "\n".join(eventos) + "\n"
