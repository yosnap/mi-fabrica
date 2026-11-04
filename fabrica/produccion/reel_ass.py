"""Subtítulos karaoke del reel en formato ASS: la palabra que suena se resalta en magenta."""

from fabrica.voz.elevenlabs import Palabra

ANCHO, ALTO = 1080, 1920
TAMANO_LETRA = 78
MARGEN_INFERIOR = 250  # zona que tapa la interfaz de Instagram y TikTok
CARACTERES_POR_LINEA = 20
LINEAS_MAX = 2
# ASS usa &HAABBGGRR. Magenta de marca #ff008c para lo cantado y blanco para lo pendiente.
_MAGENTA = "&H008C00FF"
_BLANCO = "&H00FFFFFF"
_CONTORNO = "&H00140A06"

CABECERA = f"""\
[Script Info]
ScriptType: v4.00+
PlayResX: {ANCHO}
PlayResY: {ALTO}
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Karaoke,Helvetica Neue,{TAMANO_LETRA},{_MAGENTA},{_BLANCO},{_CONTORNO},&H80000000,-1,0,0,0,100,100,0,0,1,6,2,2,70,70,{MARGEN_INFERIOR},1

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


def generar_ass(palabras: list[Palabra], duracion: float) -> str:
    """Documento ASS con una pantalla por grupo de palabras y etiquetas \\k por palabra."""
    paginas = _paginas(palabras)
    inicios = [pag[0][0].inicio for pag in paginas]
    eventos: list[str] = []
    for i, pagina in enumerate(paginas):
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
        eventos.append(f"Dialogue: 0,{_tiempo(inicios[i])},{_tiempo(fin)},Karaoke,,0,0,0,,{texto}")
    return CABECERA + "\n".join(eventos) + "\n"
