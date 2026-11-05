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
_FINAL = re.compile(r"^(dev)([^\w]*)$", re.IGNORECASE)
_WEB = re.compile(re.escape(WEB), re.IGNORECASE)


def para_voz(texto: str) -> str:
    """Texto con la web escrita como se pronuncia."""
    return _WEB.sub(" ".join(HABLADO), texto)


def restaurar(palabras: list[Palabra]) -> list[Palabra]:
    """Junta «CodeIA punto dev» de vuelta en la web, conservando los tiempos y la puntuación final."""
    resultado: list[Palabra] = []
    i = 0
    while i < len(palabras):
        trozo = palabras[i : i + len(HABLADO)]
        final = _FINAL.match(trozo[-1].texto) if len(trozo) == len(HABLADO) else None
        if final and [p.texto for p in trozo[:-1]] == list(HABLADO[:-1]):
            resultado.append(replace(trozo[0], texto=WEB + final.group(2), fin=trozo[-1].fin))
            i += len(HABLADO)
        else:
            resultado.append(palabras[i])
            i += 1
    return resultado
