"""Estación de guía: convierte el guion en una guía práctica descargable (checklist incluido).

El modelo escribe el contenido a partir del guion y de su evidencia; la lista de fuentes la pone la
fábrica con los enlaces reales de la investigación, para que el modelo no pueda inventarlos.
"""

import logging
import re

from pydantic import BaseModel, Field

from fabrica.calidad.exigencia import exigir
from fabrica.llm.clientes import ClienteLLM
from fabrica.marca import WEB
from fabrica.perfil import PERFIL

log = logging.getLogger("fabrica.guia")

SECCIONES = (3, 5)
PASOS = (2, 5)
CHECKLIST = (6, 12)
TITULO_MAX, DETALLE_MAX, ITEM_MAX = 70, 280, 110


class Paso(BaseModel):
    titulo: str = Field(description=f"Máximo {TITULO_MAX} caracteres")
    detalle: str = Field(description=f"Cómo se hace, máximo {DETALLE_MAX} caracteres")


class Seccion(BaseModel):
    titulo: str = Field(description=f"Máximo {TITULO_MAX} caracteres")
    intro: str = Field(description="Una o dos frases que sitúan la sección")
    pasos: list[Paso]


class Guia(BaseModel):
    titulo: str
    subtitulo: str = Field(description="Qué conseguirá quien la use, máximo 120 caracteres")
    introduccion: str = Field(description="Por qué importa y a quién ayuda, máximo 500 caracteres")
    secciones: list[Seccion]
    checklist: list[str] = Field(
        description=f"Casillas para marcar, máximo {ITEM_MAX} caracteres cada una"
    )
    cierre: str = Field(
        description=f"Invita a la comunidad mencionando {WEB}, máximo 300 caracteres"
    )


def revisar(g: Guia) -> list[str]:
    """Problemas comprobables de la guía; vacío si cumple."""
    p: list[str] = []
    if not SECCIONES[0] <= len(g.secciones) <= SECCIONES[1]:
        p.append(
            f"Debe tener entre {SECCIONES[0]} y {SECCIONES[1]} secciones; tiene {len(g.secciones)}."
        )
    for i, s in enumerate(g.secciones, 1):
        if not PASOS[0] <= len(s.pasos) <= PASOS[1]:
            p.append(f"Sección {i}: entre {PASOS[0]} y {PASOS[1]} pasos; tiene {len(s.pasos)}.")
        if len(s.titulo) > TITULO_MAX:
            p.append(f"Sección {i}: el título pasa de {TITULO_MAX} caracteres.")
        for j, paso in enumerate(s.pasos, 1):
            if len(paso.titulo) > TITULO_MAX or len(paso.detalle) > DETALLE_MAX:
                p.append(f"Sección {i}, paso {j}: título o detalle demasiado largo.")
    if not CHECKLIST[0] <= len(g.checklist) <= CHECKLIST[1]:
        p.append(f"El checklist debe tener entre {CHECKLIST[0]} y {CHECKLIST[1]} casillas.")
    if any(len(c) > ITEM_MAX for c in g.checklist):
        p.append(f"Alguna casilla del checklist pasa de {ITEM_MAX} caracteres.")
    if WEB not in g.cierre.lower():
        p.append(f"El cierre debe invitar a la comunidad con {WEB}.")
    texto = f"{g.titulo} {g.subtitulo} {g.introduccion} {g.cierre}"
    if re.search(r"\bPaulo\b", texto):
        p.append("No hables de Paulo en tercera persona: usa primera persona o «CodeIA».")
    return p


def acotar(g: Guia) -> Guia:
    """Recorta las secciones, los pasos y las casillas que sobran, en vez de perder la guía por ello."""
    secciones = [
        s.model_copy(update={"pasos": s.pasos[: PASOS[1]]}) for s in g.secciones[: SECCIONES[1]]
    ]
    return g.model_copy(update={"secciones": secciones, "checklist": g.checklist[: CHECKLIST[1]]})


def redactar_guia(llm: ClienteLLM, modelo: str, titulo: str, teleprompter: str) -> Guia:
    """Escribe la guía; si incumple las reglas, la reintenta una vez con los motivos."""
    base = (
        f"{PERFIL}\nTema del vídeo: {titulo}\n\nGuion del vídeo:\n{teleprompter}\n\n"
        "Escribe una guía práctica descargable que acompañe al vídeo, para que alguien pueda "
        "aplicarlo por su cuenta. Incluye un checklist final con casillas accionables. Tono de "
        "Paulo, tuteo en singular, directo y honesto. Usa solo lo que dice el guion: no inventes "
        "datos, cifras ni enlaces, y no prometas nada que no esté. Ejemplos concretos y comandos "
        "o frases literales cuando ayuden.\n\nReglas de redacción: (1) usa siempre el mismo "
        "tratamiento en todo el documento, la segunda persona del singular (tú: «describe», "
        "«aísla», «prepara», «usa», «tu agente»), nunca el plural de vosotros («revisad», "
        "«vuestro»); (2) habla en primera persona de Paulo "
        "(«yo lo hago así») o en nombre de CodeIA, nunca de Paulo en tercera persona; (3) esta guía "
        "ya ES el checklist: no prometas plantillas, versiones ni material adicional, y en el "
        "cierre invita solo a la comunidad en codeia.dev y al Discord."
    )
    guia = llm.estructurado(base, Guia, modelo, max_tokens=6000)
    problemas = revisar(guia)
    if problemas:
        log.warning("Guía con problemas, se reintenta: %s", problemas)
        guia = llm.estructurado(
            base
            + "\n\nLa versión anterior incumplía esto, corrígelo:\n- "
            + "\n- ".join(problemas),
            Guia,
            modelo,
            max_tokens=6000,
        )
        guia = acotar(guia)
        exigir("La guía", revisar(guia))
    return guia
