"""Mapa de contenido del vídeo largo: capítulos, rótulos, demos, partes prescindibles y esperas.

Lo escribe un modelo a partir de la transcripción con tiempos. El formato es el que lee la skill
`directos-codeia` en `analisis/mapa.json`, con los tiempos del vídeo original en segundos.
"""

import json
import logging
from pathlib import Path

from pydantic import BaseModel, Field

from fabrica.calidad.exigencia import exigir
from fabrica.llm.clientes import ClienteLLM
from fabrica.perfil import PERFIL

log = logging.getLogger("fabrica.video_largo.mapa")

CAPITULOS_MAX = 25
TITULO_MAX = 60
IDEA_MAX = 70
# Un modelo que ve solo texto no puede asegurar qué es prescindible: se limita cuánto puede quitar.
PRESCINDIBLE_MAX = 0.10


class Capitulo(BaseModel):
    t: float = Field(description="Segundo del original donde empieza")
    titulo: str = Field(description=f"Corto, máximo {TITULO_MAX} caracteres")


class Idea(BaseModel):
    t: float
    dur: float = Field(default=6, description="Segundos que se muestra el rótulo")
    texto: str = Field(
        description=f"Frase corta que destaque una afirmación, máx. {IDEA_MAX} caracteres"
    )


class Tramo(BaseModel):
    desde: float
    hasta: float


class Prescindible(Tramo):
    motivo: str = ""


class MapaContenido(BaseModel):
    capitulos: list[Capitulo]
    ideas: list[Idea] = []
    demos: list[Tramo] = Field(default=[], description="Tramos en que se trabaja en pantalla")
    prescindibles: list[Prescindible] = []
    esperas: list[Tramo] = Field(default=[], description="Pantalla quieta esperando a un modelo")


def revisar(m: MapaContenido, duracion: float) -> list[str]:
    problemas: list[str] = []
    caps = m.capitulos
    if not caps or caps[0].t != 0:
        problemas.append("El primer capítulo debe empezar en el segundo 0.")
    if len(caps) > CAPITULOS_MAX:
        problemas.append(f"Máximo {CAPITULOS_MAX} capítulos.")
    if [c.t for c in caps] != sorted(c.t for c in caps):
        problemas.append("Los capítulos deben ir ordenados por tiempo.")
    for c in caps:
        if not c.titulo.strip() or len(c.titulo) > TITULO_MAX:
            problemas.append(
                f"Título de capítulo vacío o de más de {TITULO_MAX} caracteres: «{c.titulo}»."
            )
    for i in m.ideas:
        if not i.texto.strip() or len(i.texto) > IDEA_MAX:
            problemas.append(f"Idea vacía o de más de {IDEA_MAX} caracteres: «{i.texto}».")
    tiempos = [c.t for c in caps] + [i.t for i in m.ideas]
    tramos = [*m.demos, *m.prescindibles, *m.esperas]
    tiempos += [t for x in tramos for t in (x.desde, x.hasta)]
    if any(t < 0 or t > duracion for t in tiempos):
        problemas.append(f"Hay tiempos fuera del vídeo, que dura {duracion:.0f} s.")
    if any(x.hasta <= x.desde for x in tramos):
        problemas.append("Cada tramo debe terminar después de empezar.")
    quitado = sum(max(0.0, p.hasta - p.desde) for p in m.prescindibles)
    if duracion and quitado > duracion * PRESCINDIBLE_MAX:
        problemas.append(
            f"Los prescindibles suman {quitado:.0f} s; máximo el {PRESCINDIBLE_MAX:.0%} del vídeo."
        )
    return problemas


def generar_mapa(
    llm: ClienteLLM, modelo: str, transcripcion: str, duracion: float
) -> MapaContenido:
    """Pide el mapa al modelo; si incumple reglas, reintenta una vez con los motivos."""
    minutos = max(1, round(duracion / 60))
    base = (
        f"{PERFIL}\nTranscripción de un directo de {minutos} minutos, con el segundo del original al "
        f"principio de cada línea:\n\n{transcripcion}\n\n"
        "Escribe el mapa de contenido para editarlo. Capítulos: unos 15 a 20 en un directo de 2 a 3 "
        f"horas (menos si es más corto), el primero en el segundo 0, títulos de máximo {TITULO_MAX} "
        f"caracteres. Ideas: aproximadamente una cada 5 minutos, afirmaciones que merezca la pena "
        f"destacar, de máximo {IDEA_MAX} caracteres. Demos: tramos en los que se trabaja en pantalla "
        "(código, terminal, una app). Esperas: tramos en que se espera a un modelo o a una instalación "
        "sin hablar de nada. Prescindibles: charla fuera de tema o problemas técnicos que no aportan. "
        "No tienes la imagen, solo lo dicho: si dudas de un tramo, déjalo fuera de demos, esperas y "
        "prescindibles. Usa solo tiempos que aparezcan en la transcripción."
    )
    mapa = llm.estructurado(base, MapaContenido, modelo, max_tokens=6000)
    problemas = revisar(mapa, duracion)
    if problemas:
        log.warning("Mapa con problemas, se reintenta: %s", problemas)
        mapa = llm.estructurado(
            base
            + "\n\nLa versión anterior incumplía esto, corrígelo:\n- "
            + "\n- ".join(problemas),
            MapaContenido,
            modelo,
            max_tokens=6000,
        )
        exigir("El mapa de contenido", revisar(mapa, duracion))
    return mapa


def escribir_mapa(mapa: MapaContenido, destino: Path) -> Path:
    destino.write_text(
        json.dumps(mapa.model_dump(), ensure_ascii=False, indent=1), encoding="utf-8"
    )
    return destino
