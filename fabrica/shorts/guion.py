"""Guion de los shorts explicativos: un modelo elige ideas del vídeo largo y escribe cada short.

Un short son 3 o 4 pantallas (número, rótulo, pictograma y pie) y un discurso continuo cortado en un
tramo por pantalla. La voz y el montaje reutilizan los del reel.
"""

import logging
import re

from pydantic import BaseModel, Field

from fabrica.calidad.exigencia import exigir
from fabrica.estilo import bloque_estilo
from fabrica.llm.clientes import ClienteLLM
from fabrica.marca import WEB
from fabrica.perfil import PERFIL
from fabrica.shorts.pictogramas import NOMBRES

log = logging.getLogger("fabrica.shorts")

# Un short es más breve que el reel: unos 35 segundos sobre 3 o 4 pantallas.
PALABRAS_MIN, PALABRAS_MAX = 65, 85
DIAPOSITIVAS_MIN, DIAPOSITIVAS_MAX = 3, 4

SHORTS_MIN, SHORTS_MAX = 3, 5
ROTULO_MAX = 28
PIE_MAX = 42
TITULO_PALABRAS = (3, 10)
TRANSCRIPCION_MAX = 120_000  # caracteres que se le pasan al modelo


class Pantalla(BaseModel):
    rotulo: str = Field(description=f"Concepto en 1 a 3 palabras, máx. {ROTULO_MAX} caracteres")
    pictograma: str = Field(description="Dibujo de la pantalla, uno de: " + ", ".join(NOMBRES))
    pie: str = Field(description=f"Frase corta bajo el dibujo, máx. {PIE_MAX} caracteres")


class Short(BaseModel):
    titulo: str = Field(description="Pregunta o afirmación corta que nombra la idea y engancha")
    pantallas: list[Pantalla]
    fragmentos: list[str] = Field(
        description="Tramos de un único discurso continuo, uno por pantalla y en su orden"
    )


class Propuesta(BaseModel):
    shorts: list[Short]


def texto_hablado(s: Short) -> str:
    return " ".join(f.strip() for f in s.fragmentos)


def revisar_short(s: Short) -> list[str]:
    """Problemas comprobables de un short; vacío si cumple."""
    p: list[str] = []
    n = len(s.titulo.split())
    if not TITULO_PALABRAS[0] <= n <= TITULO_PALABRAS[1]:
        p.append(
            f"El título debe tener entre {TITULO_PALABRAS[0]} y {TITULO_PALABRAS[1]} palabras."
        )
    if not DIAPOSITIVAS_MIN <= len(s.pantallas) <= DIAPOSITIVAS_MAX:
        p.append(f"Debe tener entre {DIAPOSITIVAS_MIN} y {DIAPOSITIVAS_MAX} pantallas.")
    if len(s.fragmentos) != len(s.pantallas):
        p.append("Debe haber exactamente un fragmento por pantalla.")
    for i, pan in enumerate(s.pantallas, 1):
        if pan.pictograma not in NOMBRES:
            p.append(f"Pantalla {i}: pictograma «{pan.pictograma}» no existe.")
        if not pan.rotulo.strip() or len(pan.rotulo) > ROTULO_MAX:
            p.append(f"Pantalla {i}: rótulo vacío o de más de {ROTULO_MAX} caracteres.")
        if not pan.pie.strip() or len(pan.pie) > PIE_MAX:
            p.append(f"Pantalla {i}: pie vacío o de más de {PIE_MAX} caracteres.")
    if any(not f.strip() for f in s.fragmentos):
        p.append("Hay fragmentos vacíos.")
    palabras = len(texto_hablado(s).split())
    if not PALABRAS_MIN <= palabras <= PALABRAS_MAX:
        p.append(
            f"El discurso debe tener entre {PALABRAS_MIN} y {PALABRAS_MAX} palabras; tiene {palabras}."
        )
    hablado = texto_hablado(s).lower()
    if re.search(rf"(?<=[\w./@-]){re.escape(WEB)}|{re.escape(WEB)}(?=[\w/@-])", hablado):
        p.append(f"Escribe {WEB} solo, sin ruta ni pegado a otras letras.")
    if s.fragmentos and WEB not in s.fragmentos[-1].lower():
        p.append(f"El último fragmento debe invitar a la comunidad con {WEB}.")
    return p


def _problemas(propuesta: Propuesta) -> list[str]:
    problemas: list[str] = []
    if not SHORTS_MIN <= len(propuesta.shorts) <= SHORTS_MAX:
        problemas.append(
            f"Propón entre {SHORTS_MIN} y {SHORTS_MAX} shorts; has propuesto {len(propuesta.shorts)}."
        )
    for i, s in enumerate(propuesta.shorts, 1):
        problemas += [f"Short {i}: {m}" for m in revisar_short(s)]
    return problemas


def redactar_shorts(
    llm: ClienteLLM, modelo: str, capitulos: str, transcripcion: str
) -> list[Short]:
    """Elige entre 3 y 5 ideas del vídeo y escribe un short de cada una. Si alguno incumple las reglas
    se reintenta con los motivos; los que siguen mal tras el reintento se descartan mientras quede alguno."""
    base = (
        f"{PERFIL}\n{bloque_estilo()}\nCapítulos del vídeo largo:\n{capitulos}\n\n"
        f"Transcripción:\n{transcripcion[:TRANSCRIPCION_MAX]}\n\n"
        f"Elige entre {SHORTS_MIN} y {SHORTS_MAX} ideas del vídeo que se entiendan solas y escribe un short "
        "explicativo vertical de unos 35 segundos de cada una: ideas distintas entre sí, sin repetir "
        "lo mismo con otras palabras. Cada short tiene "
        f"entre {DIAPOSITIVAS_MIN} y {DIAPOSITIVAS_MAX} pantallas; cada pantalla muestra un concepto con un rótulo "
        "corto (1 a 3 palabras), un pictograma y un pie, y su número es su orden. "
        f"Entre {PALABRAS_MIN} y {PALABRAS_MAX} palabras habladas por short, en un único discurso continuo "
        "cortado en un tramo por pantalla, de modo que lo que se dice coincida con lo que se ve. "
        "Arranca con el título dicho como gancho y, en la frase siguiente, explica qué es con palabras "
        "llanas; usa un ejemplo concreto; cierra invitando a pasarse por "
        f"{WEB} y a la comunidad en Discord (di «Discord» sin dar enlace). Háblale al espectador en "
        "singular. Frases completas, conectores, sin muletillas, sin emojis y sin inventar datos ni "
        "cifras que no estén en la transcripción. Escribe «agentes», sin anglicismos sueltos."
    )
    propuesta = llm.estructurado(base, Propuesta, modelo, max_tokens=6000)
    problemas = _problemas(propuesta)
    if problemas:
        log.warning("Shorts con problemas, se reintenta: %s", problemas)
        propuesta = llm.estructurado(
            base
            + "\n\nLa versión anterior incumplía esto, corrígelo:\n- "
            + "\n- ".join(problemas),
            Propuesta,
            modelo,
            max_tokens=6000,
        )
    buenos = [s for s in propuesta.shorts if not revisar_short(s)][:SHORTS_MAX]
    if not buenos:
        exigir("Los shorts", _problemas(propuesta))
    return buenos
