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
ANTETITULO_MAX = 28
TITULO_MAX = 40
ACENTO_MAX = 32
PUNTO_MAX = 90
PUNTOS_MAX = 3
TEXTO_MAX = 170


class Diapositiva(BaseModel):
    antetitulo: str = Field(
        default="",
        description=f"Etiqueta corta sobre el título, máximo {ANTETITULO_MAX} caracteres",
    )
    titulo: str = Field(description=f"Primera línea del titular, máximo {TITULO_MAX} caracteres")
    acento: str = Field(
        default="",
        description=f"Segunda línea del titular, la que se resalta de color, máximo {ACENTO_MAX} caracteres",
    )
    puntos: list[str] = Field(
        default_factory=list,
        description=f"Hasta {PUNTOS_MAX} pasos concretos y accionables, máximo {PUNTO_MAX} caracteres cada uno",
    )
    texto: str = Field(
        default="", description=f"Solo si no hay puntos; máximo {TEXTO_MAX} caracteres"
    )

    def resumen(self) -> str:
        """Todo el texto de la diapositiva en una línea, para alt y para otras estaciones."""
        partes = [f"{self.titulo} {self.acento}".strip(), *self.puntos, self.texto]
        return ". ".join(p for p in partes if p)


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
        for nombre, valor, maximo in (
            ("antetítulo", d.antetitulo, ANTETITULO_MAX),
            ("título", d.titulo, TITULO_MAX),
            ("acento", d.acento, ACENTO_MAX),
        ):
            if len(valor) > maximo:
                problemas.append(
                    f"Diapositiva {i}: el {nombre} tiene {len(valor)} caracteres (máx. {maximo})."
                )
        if len(d.puntos) > PUNTOS_MAX or any(len(x) > PUNTO_MAX for x in d.puntos):
            problemas.append(
                f"Diapositiva {i}: como mucho {PUNTOS_MAX} puntos de {PUNTO_MAX} caracteres."
            )
        if d.puntos and d.texto:
            problemas.append(
                f"Diapositiva {i}: usa puntos o texto, no los dos a la vez (el texto no se vería)."
            )
        if len(d.texto) > TEXTO_MAX:
            problemas.append(
                f"Diapositiva {i}: el texto tiene {len(d.texto)} caracteres (máx. {TEXTO_MAX})."
            )
    if c.diapositivas and WEB not in c.diapositivas[-1].resumen().lower():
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
        "guion.\n\nFormato de cada diapositiva, pensado para leerse en un segundo con una foto detrás: "
        f"un antetítulo en mayúsculas de máximo {ANTETITULO_MAX} caracteres (p. ej. «QUE NO SE TE "
        f"ACABE»), un título de máximo {TITULO_MAX} y un acento de máximo {ACENTO_MAX} que completa "
        f"la frase («Gasta menos» + «en cada mensaje»), y como mucho {PUNTOS_MAX} puntos concretos "
        f"(qué hacer exactamente) de máximo {PUNTO_MAX} caracteres, sin párrafos. La portada y la "
        "última no llevan puntos. Añade también el pie de post, que termine pidiendo comentar con "
        "una palabra o frase, no solo emojis."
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
