"""Estación de miniatura: dos variantes A/B con texto muy corto y la expresión de Paulo que mejor encaja."""

import logging

from pydantic import BaseModel, Field

from fabrica.calidad.exigencia import exigir
from fabrica.llm.clientes import ClienteLLM
from fabrica.perfil import PERFIL

log = logging.getLogger("fabrica.miniatura")

PALABRAS_MAX = 4
CARACTERES_MAX = 28
PALABRA_MAX = 11  # una palabra más larga no cabe con letra legible


class Variante(BaseModel):
    texto: str = Field(description=f"Máximo {PALABRAS_MAX} palabras y {CARACTERES_MAX} caracteres")
    resaltar: str = Field(description="Una palabra del texto que va en color de acento")
    expresion: str = Field(description="Una de las expresiones disponibles, tal cual")


class Miniaturas(BaseModel):
    a: Variante
    b: Variante


def revisar(m: Miniaturas, expresiones: list[str]) -> list[str]:
    problemas: list[str] = []
    for nombre, v in (("A", m.a), ("B", m.b)):
        if len(v.texto.split()) > PALABRAS_MAX or len(v.texto) > CARACTERES_MAX:
            problemas.append(
                f"Variante {nombre}: «{v.texto}» tiene {len(v.texto.split())} palabras y "
                f"{len(v.texto)} caracteres; debe tener máximo {PALABRAS_MAX} palabras y "
                f"{CARACTERES_MAX} caracteres. Recórtalo contando las palabras una a una."
            )
        if any(len(w) > PALABRA_MAX for w in v.texto.split()):
            problemas.append(
                f"Variante {nombre}: ninguna palabra puede pasar de {PALABRA_MAX} letras."
            )
        if v.resaltar.lower() not in v.texto.lower().split():
            problemas.append(f"Variante {nombre}: la palabra a resaltar debe estar en el texto.")
        if v.expresion not in expresiones:
            problemas.append(f"Variante {nombre}: la expresión debe ser una de {expresiones}.")
    if m.a.texto.strip().lower() == m.b.texto.strip().lower():
        problemas.append("Las dos variantes deben ser distintas.")
    return problemas


def redactar_miniaturas(
    llm: ClienteLLM, modelo: str, titulo: str, teleprompter: str, expresiones: list[str]
) -> Miniaturas:
    """Propone las variantes A/B; si incumplen las reglas, reintenta una vez con los motivos."""
    base = (
        f"{PERFIL}\nVídeo: {titulo}\n\nGuion:\n{teleprompter[:3500]}\n\n"
        "Diseña dos miniaturas de YouTube distintas para probar cuál funciona mejor (A/B). Cada "
        f"una lleva un texto de máximo {PALABRAS_MAX} palabras y {CARACTERES_MAX} caracteres en total "
        "(espacios incluidos; cuéntalos) que provoque curiosidad sin "
        "engañar: promete lo que el vídeo cumple y no uses mayúsculas ni signos de más. Marca "
        "una palabra para resaltar. Elige la expresión de Paulo que encaje con el texto, entre: "
        f"{', '.join(expresiones)}. Que A y B cambien de enfoque, no solo de palabras."
    )
    m = llm.estructurado(base, Miniaturas, modelo)
    problemas = revisar(m, expresiones)
    if problemas:
        log.warning("Miniaturas con problemas, se reintenta: %s", problemas)
        m = llm.estructurado(
            base + "\n\nLa versión anterior incumplía esto:\n- " + "\n- ".join(problemas),
            Miniaturas,
            modelo,
        )
        exigir("Las miniaturas", revisar(m, expresiones))
    return m
