"""Estación de reel: escribe un guion hablado continuo, cortado en un tramo por diapositiva.

El texto entero se lee como un solo discurso con hilo; los tramos solo marcan en qué palabra cambia la imagen.

La voz vive en `fabrica.voz.elevenlabs` y el montaje en `fabrica.produccion.reel_mp4`.
"""

import logging

from pydantic import BaseModel, Field

from fabrica.calidad.exigencia import exigir
from fabrica.estilo import bloque_estilo
from fabrica.llm.clientes import ClienteLLM
from fabrica.marca import WEB
from fabrica.perfil import PERFIL

log = logging.getLogger("fabrica.reel")

PALABRAS_MIN = 75
PALABRAS_MAX = 100
PALABRAS_MIN_FRAGMENTO = 8  # por debajo suenan a pie de diapositiva, no a explicación


class TextoReel(BaseModel):
    fragmentos: list[str] = Field(
        description="Tramos de un único discurso continuo, uno por diapositiva y en su orden; al unirlos se leen seguidos"
    )


def texto_hablado(t: TextoReel) -> str:
    return " ".join(f.strip() for f in t.fragmentos)


def revisar(t: TextoReel, diapositivas: int) -> list[str]:
    """Problemas comprobables del texto hablado; vacío si cumple."""
    problemas: list[str] = []
    if len(t.fragmentos) != diapositivas:
        problemas.append(
            f"Debe haber exactamente un fragmento por diapositiva ({diapositivas}); hay {len(t.fragmentos)}."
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
    if t.fragmentos and WEB not in t.fragmentos[-1].lower():
        problemas.append(f"El último fragmento debe invitar a la comunidad con {WEB}.")
    return problemas


def redactar_reel(
    llm: ClienteLLM, modelo: str, teleprompter: str, diapositivas: list[str]
) -> TextoReel:
    """Escribe lo que dirá la voz del reel; si incumple las reglas, reintenta una vez con los motivos."""
    listado = "\n".join(f"{i}. {d}" for i, d in enumerate(diapositivas, 1))
    base = (
        f"{PERFIL}\n{bloque_estilo()}\nGuion del vídeo largo:\n{teleprompter}\n\n"
        f"Diapositivas del carrusel que se verán mientras hablas:\n{listado}\n\n"
        f"Escribe el guion hablado de un reel vertical de 30 a 45 segundos: entre {PALABRAS_MIN} y "
        f"{PALABRAS_MAX} palabras en total. Es UN solo discurso continuo, como si Paulo se lo "
        "explicara a alguien que no ve las diapositivas ni ha visto el vídeo largo: con gancho, "
        "problema, solución paso a paso y cierre, unidos por conectores (por eso, así que, pero, "
        "entonces) y explicando el porqué de cada cosa. Frases completas de 8 a 20 palabras, salvo "
        "alguna muy corta de énfasis dentro de un fragmento; prohibidos los pies de diapositiva. "
        f"Corta el discurso en {len(diapositivas)} fragmentos, uno por diapositiva y en su orden, "
        "de modo que cada fragmento empiece cuando se muestra esa diapositiva y, leídos todos "
        "seguidos, suenen como una sola charla. El primero abre con un gancho en la primera "
        f"frase. El último cierra invitando a la comunidad con {WEB}. Escribe siempre «agentes», "
        "sin mezclar con anglicismos sueltos. En este reel háblale al espectador en singular "
        "(«revisa», «pásate», «si quieres»), aunque el estilo de arriba use el plural: un reel se "
        "oye de uno en uno. Que no suene a lista de pasos: incluye UN ejemplo concreto y vívido "
        "(qué pasa de verdad si no lo haces) y razona el porqué en voz alta. La entonación de la "
        "voz sale de la puntuación, así que escribe con ritmo: mezcla frases largas con alguna muy "
        "corta para dar énfasis, usa una pregunta retórica, comas donde se respira y puntos donde "
        "se hace una pausa. Tono de Paulo hablando, sin muletillas de improvisación, solo lo que "
        "dice el guion: no inventes datos ni cifras. Sin emojis ni indicaciones escénicas: es "
        "texto para leer en voz alta."
    )
    texto = llm.estructurado(base, TextoReel, modelo, max_tokens=2000)
    problemas = revisar(texto, len(diapositivas))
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
        exigir("El texto del reel", revisar(texto, len(diapositivas)))
    return texto
