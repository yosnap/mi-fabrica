"""Estación de carrusel: condensa el guion en diapositivas (texto) y comprueba que caben y se leen.

El renderizado a imagen vive en `fabrica.produccion.carrusel_png`.
"""

import logging

from pydantic import BaseModel, Field

from fabrica.calidad.exigencia import exigir
from fabrica.llm.clientes import ClienteLLM
from fabrica.marca import WEB
from fabrica.perfil import PERFIL

log = logging.getLogger("fabrica.carrusel")

DIAPOSITIVAS_MIN = 6
DIAPOSITIVAS_MAX = 9
TITULO_MAX = 60
TEXTO_MAX = 170


class Diapositiva(BaseModel):
    titulo: str = Field(description=f"Idea clave, máximo {TITULO_MAX} caracteres")
    texto: str = Field(default="", description=f"Apoyo breve, máximo {TEXTO_MAX} caracteres")


class Carrusel(BaseModel):
    diapositivas: list[Diapositiva]
    pie_de_post: str = Field(description="Texto que acompaña al carrusel en la red social")


def revisar(c: Carrusel) -> list[str]:
    """Problemas comprobables del carrusel; vacío si cumple."""
    problemas: list[str] = []
    n = len(c.diapositivas)
    if not DIAPOSITIVAS_MIN <= n <= DIAPOSITIVAS_MAX:
        problemas.append(
            f"Debe tener entre {DIAPOSITIVAS_MIN} y {DIAPOSITIVAS_MAX} diapositivas; tiene {n}."
        )
    for i, d in enumerate(c.diapositivas, 1):
        if len(d.titulo) > TITULO_MAX:
            problemas.append(
                f"Diapositiva {i}: el título tiene {len(d.titulo)} caracteres (máx. {TITULO_MAX})."
            )
        if len(d.texto) > TEXTO_MAX:
            problemas.append(
                f"Diapositiva {i}: el texto tiene {len(d.texto)} caracteres (máx. {TEXTO_MAX})."
            )
    if c.diapositivas and WEB not in (c.diapositivas[-1].titulo + c.diapositivas[-1].texto).lower():
        problemas.append(f"La última diapositiva debe invitar a la comunidad con {WEB}.")
    return problemas


def _acotar(c: Carrusel) -> Carrusel:
    """Si sobran diapositivas, quita las de en medio y conserva el gancho y la invitación final."""
    if len(c.diapositivas) <= DIAPOSITIVAS_MAX:
        return c
    return c.model_copy(
        update={"diapositivas": [*c.diapositivas[: DIAPOSITIVAS_MAX - 1], c.diapositivas[-1]]}
    )


def redactar_carrusel(llm: ClienteLLM, modelo: str, teleprompter: str) -> Carrusel:
    """Resume el guion en un carrusel; si incumple las reglas, lo reintenta una vez con los motivos."""
    base = (
        f"{PERFIL}\nGuion del vídeo largo:\n{teleprompter}\n\n"
        f"Convierte el guion en un carrusel de {DIAPOSITIVAS_MIN} a {DIAPOSITIVAS_MAX} diapositivas "
        "para redes. La primera es el gancho (una promesa concreta, no un título genérico). Cada "
        "una defiende una sola idea. La última invita a la comunidad con "
        f"{WEB}. Mismo tono de Paulo, tuteo en plural, sin promesas exageradas, solo lo que dice el "
        f"guion. Título de máximo {TITULO_MAX} caracteres y texto de apoyo de máximo {TEXTO_MAX}. "
        "Añade también el pie de post."
    )
    carrusel = llm.estructurado(base, Carrusel, modelo, max_tokens=3000)
    problemas = revisar(carrusel)
    if problemas:
        log.warning("Carrusel con problemas, se reintenta: %s", problemas)
        carrusel = llm.estructurado(
            base
            + "\n\nLa versión anterior incumplía esto, corrígelo:\n- "
            + "\n- ".join(problemas),
            Carrusel,
            modelo,
            max_tokens=3000,
        )
        carrusel = _acotar(carrusel)
        exigir("El carrusel", revisar(carrusel))
    return carrusel
