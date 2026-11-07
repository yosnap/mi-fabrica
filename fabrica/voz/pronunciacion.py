"""Cómo se escribe para la voz lo que en pantalla se lee de otra forma.

La voz lee «codeia.dev» como «Codella» y «CodeIA» como «Coda ya». Se le manda «Codeía punto dev», con
tilde para que separe «í-a», y al volver las palabras de
esa expresión se juntan otra vez en «codeia.dev» para que los subtítulos y el recuento de palabras por
diapositiva sigan viendo el texto original.
"""

import re
from dataclasses import replace

from fabrica.marca import WEB
from fabrica.voz.elevenlabs import Palabra

HABLADO = ("Codeía", "punto", "dev")
_INICIO = re.compile(r"^([^\w]*)(Codeía)$")
_FINAL = re.compile(r"^(dev)([^\w]*)$", re.IGNORECASE)
_WEB = re.compile(re.escape(WEB), re.IGNORECASE)


# Términos técnicos que la voz lee mal, con la grafía que se le manda. Cada forma hablada es una sola
# palabra (sin espacios ni guiones) para poder devolver los tiempos al término original. Se afinan
# escuchando el resultado.
TERMINOS = {
    "worktree": "uórktri",
    "GitHub": "Guitjab",
    "commit": "cómit",
    "push": "push",
    "API": "ápei",
    "JSON": "Yéison",
    "YAML": "Yámel",
    "Python": "Páizon",
    "Docker": "Dóker",
    "Claude": "Clod",
    "Anthropic": "Antrópic",
    "OpenAI": "Ópenei",
    "Supabase": "Súpabeis",
    "deploy": "diplói",
}
_A_VOZ = re.compile(r"\b(" + "|".join(map(re.escape, TERMINOS)) + r")\b", re.IGNORECASE)
_POR_MINUSCULAS = {original.lower(): hablado for original, hablado in TERMINOS.items()}
_DE_VOZ = {hablado.lower(): original for original, hablado in TERMINOS.items()}
_PALABRA = re.compile(r"^([^\w]*)(\w+)([^\w]*)$")


def _con_mayuscula_de(modelo: str, texto: str) -> str:
    return texto[:1].upper() + texto[1:] if modelo[:1].isupper() else texto


def _termino_a_voz(m: re.Match[str]) -> str:
    return _con_mayuscula_de(m.group(1), _POR_MINUSCULAS[m.group(1).lower()])


def para_voz(texto: str) -> str:
    """Texto con la web y los términos técnicos escritos como se pronuncian."""
    return _A_VOZ.sub(_termino_a_voz, _WEB.sub(" ".join(HABLADO), texto))


def _restaurar_termino(palabra: Palabra) -> Palabra:
    m = _PALABRA.match(palabra.texto)
    original = _DE_VOZ.get(m.group(2).lower()) if m else None
    if not m or original is None:
        return palabra
    return replace(
        palabra,
        texto=m.group(1) + _con_mayuscula_de(m.group(2), original) + m.group(3),
    )


def restaurar(palabras: list[Palabra]) -> list[Palabra]:
    """Devuelve la web y los términos técnicos a su grafía original, conservando tiempos y puntuación."""
    resultado: list[Palabra] = []
    i = 0
    while i < len(palabras):
        trozo = palabras[i : i + len(HABLADO)]
        final = _FINAL.match(trozo[-1].texto) if len(trozo) == len(HABLADO) else None
        inicio = _INICIO.match(trozo[0].texto) if trozo else None
        if final and inicio and trozo[1].texto == HABLADO[1]:
            texto = inicio.group(1) + WEB + final.group(2)
            resultado.append(replace(trozo[0], texto=texto, fin=trozo[-1].fin))
            i += len(HABLADO)
        else:
            resultado.append(_restaurar_termino(palabras[i]))
            i += 1
    return resultado
