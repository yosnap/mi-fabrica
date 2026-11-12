"""Ficha de YouTube del vídeo largo: título, descripción y etiquetas, más la miniatura."""

import logging
from pathlib import Path

from pydantic import BaseModel, Field

from fabrica.calidad.exigencia import exigir
from fabrica.llm.clientes import ClienteLLM
from fabrica.marca import WEB
from fabrica.perfil import PERFIL

log = logging.getLogger("fabrica.video_largo.ficha")

TITULO_MAX = 90
ETIQUETAS_MAX = 12
RESUMEN_MAX = 900


class Ficha(BaseModel):
    titulo: str = Field(description=f"Título para YouTube, máximo {TITULO_MAX} caracteres")
    resumen: str = Field(
        description=f"Un párrafo que cuenta qué se ve, máximo {RESUMEN_MAX} caracteres"
    )
    etiquetas: list[str] = Field(description=f"Hasta {ETIQUETAS_MAX} etiquetas, sin # ni comas")


def revisar(f: Ficha) -> list[str]:
    problemas: list[str] = []
    if not f.titulo.strip() or len(f.titulo) > TITULO_MAX:
        problemas.append(f"El título debe tener entre 1 y {TITULO_MAX} caracteres.")
    if not f.resumen.strip() or len(f.resumen) > RESUMEN_MAX:
        problemas.append(f"El resumen debe tener entre 1 y {RESUMEN_MAX} caracteres.")
    if any(c in f.titulo + f.resumen for c in "<>"):
        problemas.append("El título y el resumen no pueden llevar < ni >: YouTube los rechaza.")
    if len(f.etiquetas) > ETIQUETAS_MAX:
        problemas.append(f"Máximo {ETIQUETAS_MAX} etiquetas.")
    return problemas


def redactar_ficha(llm: ClienteLLM, modelo: str, capitulos: str, muestra: str) -> Ficha:
    """Título, resumen y etiquetas a partir de los capítulos y del arranque de la transcripción."""
    base = (
        f"{PERFIL}\nCapítulos del vídeo:\n{capitulos}\n\nArranque de la transcripción:\n{muestra}\n\n"
        "Escribe la ficha de YouTube de este directo largo: un título que prometa lo que el vídeo "
        "cumple, sin mayúsculas ni signos de más; un párrafo de resumen con tuteo en singular; "
        "etiquetas útiles para buscarlo. No inventes enlaces ni material que no se mencione."
    )
    ficha = llm.estructurado(base, Ficha, modelo)
    problemas = revisar(ficha)
    if problemas:
        log.warning("Ficha con problemas, se reintenta: %s", problemas)
        ficha = llm.estructurado(
            base
            + "\n\nLa versión anterior incumplía esto, corrígelo:\n- "
            + "\n- ".join(problemas),
            Ficha,
            modelo,
        )
        exigir("La ficha de YouTube", revisar(ficha))
    return ficha


def descripcion(ficha: Ficha, capitulos: str) -> str:
    """La descripción que se sube: resumen, capítulos (los de la skill, con marcas de tiempo) y web."""
    return f"{ficha.resumen}\n\n📌 Contenido\n{capitulos.strip()}\n\nComunidad CodeIA: {WEB}\n"


def escribir_ficha(ficha: Ficha, capitulos: str, carpeta: Path) -> None:
    """Deja los ficheros que `directo.py publicar` usa para la descripción y las etiquetas."""
    (carpeta / "descripcion-youtube.txt").write_text(
        descripcion(ficha, capitulos), encoding="utf-8"
    )
    etiquetas = [e.strip().lstrip("#") for e in ficha.etiquetas if e.strip()]
    (carpeta / "etiquetas-youtube.txt").write_text("\n".join(etiquetas) + "\n", encoding="utf-8")
