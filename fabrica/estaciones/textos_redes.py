"""Estación de textos por red: adapta el mensaje del carrusel a cada red social con sus límites."""

import logging
import re

from pydantic import BaseModel, Field

from fabrica.calidad import herramientas as calidad_herramientas
from fabrica.calidad.exigencia import exigir
from fabrica.ideas.catalogo import herramientas_propias
from fabrica.llm.clientes import ClienteLLM
from fabrica.marca import WEB
from fabrica.perfil import PERFIL

log = logging.getLogger("fabrica.textos_redes")

LIMITES = {"instagram": 2000, "facebook": 900, "linkedin": 1400, "x": 270}
HASHTAGS_MAX = 10
HUECO_MINIMO = 20  # caracteres de texto que ha de quedar junto al enlace
REDES = tuple(LIMITES)


class TextosRedes(BaseModel):
    instagram: str = Field(description="Pie del carrusel con 5 a 8 hashtags al final")
    facebook: str = Field(description="Pie del carrusel, cercano y breve")
    linkedin: str = Field(description="Pie más profesional, con un párrafo de contexto")
    x: str = Field(description="Un solo mensaje, máximo 270 caracteres, con el gancho")


def revisar(t: TextosRedes, enlace: str | None = None) -> list[str]:
    problemas: list[str] = []
    for red in REDES:
        texto = getattr(t, red)
        if not texto.strip():
            problemas.append(f"{red}: el texto está vacío.")
        elif len(texto) > LIMITES[red]:
            problemas.append(f"{red}: {len(texto)} caracteres; máximo {LIMITES[red]}.")
    if len(re.findall(r"#\w+", t.instagram)) > HASHTAGS_MAX:
        problemas.append(f"instagram: máximo {HASHTAGS_MAX} hashtags.")
    for red in ("facebook", "linkedin"):
        if WEB not in getattr(t, red).lower():
            problemas.append(f"{red}: debe incluir {WEB}.")
    herramientas = herramientas_propias()
    for red in REDES:
        problemas += [
            f"{red}: {p}" for p in calidad_herramientas.poco_visibles(getattr(t, red), herramientas)
        ]
    if enlace:
        for red in REDES:
            if enlace not in getattr(t, red):
                problemas.append(f"{red}: debe incluir el enlace al artículo {enlace}.")
    return problemas


def _con_enlace(t: TextosRedes, enlace: str | None) -> TextosRedes:
    """Añade el enlace al final de cada red que aún no lo lleve, recortando el texto para que quepa."""
    if not enlace:
        return t
    nuevos = {}
    for red in REDES:
        texto = getattr(t, red)
        if enlace not in texto:
            cola = f"\n{enlace}"
            hueco = LIMITES[red] - len(cola)
            if hueco < HUECO_MINIMO:
                raise ValueError(
                    f"El enlace ({len(enlace)} caracteres) no deja sitio para texto en {red} "
                    f"(máximo {LIMITES[red]}): usa una URL más corta"
                )
            if len(texto) > hueco:
                partes = texto[: hueco - 1].rsplit(None, 1)
                texto = (partes[0].rstrip() if partes else "") + "…"
            texto += cola
        nuevos[red] = texto
    return t.model_copy(update=nuevos)


def _recortar(t: TextosRedes) -> TextosRedes:
    """Corta lo que pasa del límite de cada red, por una palabra entera y con puntos suspensivos."""
    nuevos = {}
    for red in REDES:
        texto = getattr(t, red)
        if len(texto) > LIMITES[red]:
            texto = texto[: LIMITES[red] - 1].rsplit(None, 1)[0].rstrip() + "…"
        nuevos[red] = texto
    return t.model_copy(update=nuevos)


def redactar_textos(
    llm: ClienteLLM,
    modelo: str,
    titulo: str,
    pie: str,
    diapositivas: list[str],
    enlace: str | None = None,
) -> TextosRedes:
    """Escribe un texto por red; si incumple límites o reglas, reintenta una vez con los motivos.

    `enlace` es el del artículo del que parte la pieza: todas las redes lo llevan."""
    resumen = "\n".join(f"- {d}" for d in diapositivas)
    base = (
        f"{PERFIL}\nTema: {titulo}\n\nPie de post base:\n{pie}\n\nDiapositivas del carrusel:\n{resumen}\n\n"
        "Escribe el texto que acompaña al carrusel en cada red, con el tono de Paulo y tuteo en "
        "singular («revisa», «tu agente»), nunca el plural de vosotros. Respeta los límites de caracteres, usa solo lo que dicen las diapositivas, no "
        f"prometas material que no exista y no inventes enlaces. Facebook y LinkedIn invitan a {WEB}. "
        "No añadas llamada a la acción de la guía: se añade aparte."
        f"{calidad_herramientas.bloque_prompt()}"
        + (
            f" Todas las redes llevan el enlace al artículo, copiado tal cual: {enlace}"
            if enlace
            else ""
        )
    )
    textos = llm.estructurado(base, TextosRedes, modelo)
    problemas = revisar(textos, enlace)
    if problemas:
        log.warning("Textos con problemas, se reintenta: %s", problemas)
        textos = llm.estructurado(
            base
            + "\n\nLa versión anterior incumplía esto, corrígelo:\n- "
            + "\n- ".join(problemas),
            TextosRedes,
            modelo,
        )
        textos = _recortar(_con_enlace(textos, enlace))
        exigir("Los textos por red", revisar(textos, enlace))
    return textos
