"""Resaltado de sintaxis mínimo para las líneas de la escena «terminal» del reel animado."""

import re
from html import escape

PALABRAS_CLAVE = frozenset(
    {
        *("def", "class", "return", "import", "from", "as", "if", "elif", "else", "for"),
        *("while", "in", "not", "and", "or", "is", "with", "try", "except", "const", "let"),
        *("var", "function", "async", "await", "export", "default", "new", "true", "false"),
        *("null", "True", "False", "None"),
    }
)
_TOKEN = re.compile(
    r"""(?P<co>\#.*$)
    |(?P<st>"[^"]*"|'[^']*'|`[^`]*`)
    |(?P<ur>https?://\S+|(?<![\w])(?:\./|~/|/)[\w./~-]+)
    |(?P<fl>(?<![\w-])--?[A-Za-z][\w-]*)
    |(?P<nu>\b\d+(?:[.,]\d+)?\b)
    |(?P<op>&&|\|\||[|><;=]+)
    |(?P<id>[A-Za-z_][\w.-]*)""",
    re.VERBOSE,
)
PROMPTS = ("$ ", "> ")


def trozos(linea: str) -> list[tuple[str, str]]:
    """La línea partida en (clase, texto) que cubren cada carácter; la clase vacía es texto normal."""
    salida: list[tuple[str, str]] = []
    resto = linea
    if linea.startswith(PROMPTS):
        salida.append(("p", linea[:2]))
        resto = linea[2:]
    elif linea.lstrip().startswith("#"):
        return [("co", linea)]
    primero_pendiente = bool(salida)  # la primera palabra de una orden es el programa
    pos = 0
    for m in _TOKEN.finditer(resto):
        if m.start() > pos:
            salida.append(("", resto[pos : m.start()]))
        clase = m.lastgroup or ""
        if clase == "id":
            if primero_pendiente:
                clase = "cm"
            elif m.group() in PALABRAS_CLAVE:
                clase = "kw"
            else:
                clase = ""
        if clase != "co" or not salida or salida[-1][0] != "co":
            salida.append((clase, m.group()))
        if m.lastgroup == "id":
            primero_pendiente = False
        elif m.group() in ("|", "&&", "||", ";") and linea.startswith(PROMPTS):
            primero_pendiente = True
        pos = m.end()
    if pos < len(resto):
        salida.append(("", resto[pos:]))
    if not linea.startswith(PROMPTS) and all(c == "" for c, _ in salida):
        return [("sa", linea)]  # salida de una orden: sin color de código
    return salida


def html_linea(linea: str) -> tuple[str, int]:
    """Los trozos de la línea como <span data-s>, y su número de caracteres.

    El texto va completo en `data-s` y en el contenido: la plantilla lo recorta según el instante."""
    partes = [
        f'<span class="{clase}" data-s="{escape(texto, quote=True)}">{escape(texto)}</span>'
        for clase, texto in trozos(linea)
    ]
    return "".join(partes), len(linea)
