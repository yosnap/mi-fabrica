"""Estación de reel: elige UNA idea del carrusel y escribe un guion hablado continuo para explicarla.

El texto entero se lee como un solo discurso con hilo; los tramos solo marcan en qué palabra cambia la
imagen. La voz vive en `fabrica.voz.elevenlabs` y el montaje en `fabrica.produccion.reel_mp4`.
"""

import logging
import re

from pydantic import BaseModel, Field

from fabrica.calidad import hechos as calidad_hechos
from fabrica.calidad.exigencia import exigir
from fabrica.estilo import bloque_estilo
from fabrica.llm.clientes import ClienteLLM
from fabrica.marca import WEB
from fabrica.perfil import PERFIL

log = logging.getLogger("fabrica.reel")

PALABRAS_MIN = 65
PALABRAS_MAX = 85
PALABRAS_MIN_FRAGMENTO = 8  # por debajo suenan a pie de diapositiva, no a explicación
DIAPOSITIVAS_MIN = 3
DIAPOSITIVAS_MAX = 4
PALABRAS_TITULO = (3, 10)
GANCHOS = 3


class TextoReel(BaseModel):
    titulo: str = Field(
        description="Título del reel: pregunta o afirmación corta que nombra la idea y engancha; "
        "se ve como tarjeta de apertura mientras suena el gancho"
    )
    ganchos: list[str] = Field(
        default_factory=list,
        description="Tres ganchos distintos de apertura (pregunta, dato que sorprende, afirmación que "
        "rompe una creencia); el título es el mejor de los tres, copiado tal cual",
    )
    diapositivas: list[int] = Field(
        description="Números (desde 1) de las 3 o 4 diapositivas del carrusel que explican la idea elegida, "
        "en orden ascendente"
    )
    fragmentos: list[str] = Field(
        description="Tramos de un único discurso continuo, uno por diapositiva elegida y en su orden; "
        "al unirlos se leen seguidos"
    )


def texto_hablado(t: TextoReel) -> str:
    return " ".join(f.strip() for f in t.fragmentos)


def revisar(t: TextoReel, diapositivas: int) -> list[str]:
    """Problemas comprobables del texto hablado; vacío si cumple."""
    problemas: list[str] = []
    n_titulo = len(t.titulo.split())
    if not PALABRAS_TITULO[0] <= n_titulo <= PALABRAS_TITULO[1]:
        problemas.append(
            f"El título debe tener entre {PALABRAS_TITULO[0]} y {PALABRAS_TITULO[1]} palabras; "
            f"tiene {n_titulo}."
        )
    if len(t.ganchos) != GANCHOS or t.titulo.strip() not in [g.strip() for g in t.ganchos]:
        problemas.append(
            f"Escribe {GANCHOS} ganchos distintos y usa como título uno de ellos, copiado tal cual."
        )
    if not DIAPOSITIVAS_MIN <= len(t.diapositivas) <= DIAPOSITIVAS_MAX:
        problemas.append(
            f"Elige entre {DIAPOSITIVAS_MIN} y {DIAPOSITIVAS_MAX} diapositivas; has elegido {len(t.diapositivas)}."
        )
    if t.diapositivas != sorted(set(t.diapositivas)) or any(
        not 1 <= d <= diapositivas for d in t.diapositivas
    ):
        problemas.append(
            f"Las diapositivas deben ser números distintos entre 1 y {diapositivas}, en orden ascendente."
        )
    if len(t.fragmentos) != len(t.diapositivas):
        problemas.append(
            f"Debe haber exactamente un fragmento por diapositiva elegida ({len(t.diapositivas)}); "
            f"hay {len(t.fragmentos)}."
        )
    vacios = [i for i, f in enumerate(t.fragmentos, 1) if not f.strip()]
    if vacios:
        problemas.append(f"Fragmentos vacíos: {vacios}.")
    cortos = [
        i
        for i, f in enumerate(t.fragmentos, 1)
        if f.strip() and len(f.split()) < PALABRAS_MIN_FRAGMENTO
    ]
    if cortos:
        problemas.append(
            f"Los fragmentos {cortos} tienen menos de {PALABRAS_MIN_FRAGMENTO} palabras: "
            "escribe frases completas, no pies de diapositiva."
        )
    palabras = len(texto_hablado(t).split())
    if not PALABRAS_MIN <= palabras <= PALABRAS_MAX:
        problemas.append(
            f"El texto debe tener entre {PALABRAS_MIN} y {PALABRAS_MAX} palabras; tiene {palabras}."
        )
    if re.search(
        rf"(?<=[\w./@-]){re.escape(WEB)}|{re.escape(WEB)}(?=[\w/@-])",
        texto_hablado(t).lower(),
    ):
        problemas.append(f"Escribe {WEB} solo, sin ruta, sin «www.» ni pegado a otras letras.")
    if t.fragmentos and WEB not in t.fragmentos[-1].lower():
        problemas.append(f"El último fragmento debe invitar a la comunidad con {WEB}.")
    return problemas


def _problemas(
    llm: ClienteLLM,
    modelo_revision: str,
    texto: TextoReel,
    diapositivas: int,
    hechos: list[str] | None,
) -> list[str]:
    """Reglas del texto y, si se dan los hechos, primera persona sin respaldo en lo que dirá la voz."""
    problemas = revisar(texto, diapositivas)
    if hechos is not None:
        problemas += calidad_hechos.revisar(llm, modelo_revision, texto_hablado(texto), hechos)
    return problemas


def redactar_reel(
    llm: ClienteLLM,
    modelo: str,
    teleprompter: str,
    diapositivas: list[str],
    hechos: list[str] | None = None,
    modelo_revision: str | None = None,
) -> TextoReel:
    """Elige la idea y escribe lo que dirá la voz; si incumple las reglas, reintenta con los motivos.

    `hechos` activa el revisor de primera persona (None lo omite; [] bloquea toda vivencia)."""
    listado = "\n".join(f"{i}. {d}" for i, d in enumerate(diapositivas, 1))
    base = (
        f"{PERFIL}\n{bloque_estilo()}{calidad_hechos.bloque_prompt(hechos)}\nGuion del vídeo largo:\n{teleprompter}\n\n"
        f"Diapositivas del carrusel:\n{listado}\n\n"
        "Escribe el guion hablado de un reel vertical de unos 35 segundos que explique UNA sola "
        "idea del carrusel, la más fácil de entender para alguien que no sabe del tema. Elige "
        f"entre {DIAPOSITIVAS_MIN} y {DIAPOSITIVAS_MAX} diapositivas que cuenten esa idea y deja "
        "fuera el resto aunque sea interesante: no hace falta cubrir el carrusel. El reel solo "
        "enseña esas diapositivas, así que lo que dices debe coincidir con lo que se ve en cada "
        f"una. Entre {PALABRAS_MIN} y {PALABRAS_MAX} palabras en total.\n\n"
        "Primero los ganchos: escribe tres distintos para abrir (una pregunta, un dato que "
        "sorprende, una afirmación que rompe una creencia), de 3 a 8 palabras cada uno, y quédate "
        "con el mejor como título, copiado tal cual. En los primeros tres segundos tiene que "
        "quedar claro de qué va y por qué le importa a quien lo oye. El guion arranca con ese "
        "gancho dicho en voz alta y, en la frase siguiente, explica con palabras llanas qué es "
        "eso antes de nada más.\n\n"
        "Cómo explicarlo: gancho; qué es; qué problema resuelve y por qué ocurre, con "
        "UN ejemplo concreto y vívido (qué pasa de verdad); cómo se usa, paso a paso; y el "
        "cierre corto y natural en dos frases: primero una pregunta que diga lo que gana quien "
        "sigue, que nombre los trucos, las guías y Claude («¿Quieres más trucos y guías para "
        f"usar Claude en tus desarrollos?»; no la acortes) y luego la invitación: pásate por {WEB} y únete a "
        "nuestra comunidad en Discord (di «Discord» sin dar ningún enlace). Sin presumir de "
        "comunidad ni de actividad. La primera vez que uses "
        "un término técnico (worktree, merge, prompt...) explícalo en media frase. Si la noticia "
        "no es la idea, resúmela en una sola frase o déjala fuera. Es UN solo discurso con hilo; "
        "los fragmentos solo lo cortan en un tramo por diapositiva elegida.\n\n"
        "Ritmo para la voz: escribe como se habla, no como se escribe. Frases cortas, de 6 a 15 "
        "palabras, una idea por frase, con algún punto y aparte que deje respirar; alterna alguna "
        "frase muy corta («Pasa más de lo que crees.») con otras más largas. El ritmo lo marcan "
        "los puntos, las comas y las preguntas retóricas: la voz no entiende etiquetas de pausa ni "
        "indicaciones, así que no las escribas. Evita las frases largas con muchas subordinadas.\n\n"
        "Escribe siempre «agentes», sin mezclar con anglicismos sueltos. En este reel háblale al "
        "espectador en singular («revisa», «pásate», «si quieres»), aunque el estilo de arriba use "
        "el plural: un reel se oye de uno en uno. Tono "
        "de Paulo hablando, sin muletillas de improvisación, solo lo que dice el guion: no "
        "inventes datos ni cifras. Sin emojis ni indicaciones escénicas: es texto para leer en "
        "voz alta."
    )
    revisor = modelo_revision or modelo
    texto = llm.estructurado(base, TextoReel, modelo, max_tokens=2000)
    problemas = _problemas(llm, revisor, texto, len(diapositivas), hechos)
    if problemas:
        log.warning("Texto del reel con problemas, se reintenta: %s", problemas)
        texto = llm.estructurado(
            base
            + "\n\nLa versión anterior incumplía esto, corrígelo:\n- "
            + "\n- ".join(problemas),
            TextoReel,
            modelo,
            max_tokens=2000,
        )
        exigir("El texto del reel", _problemas(llm, revisor, texto, len(diapositivas), hechos))
    return texto
