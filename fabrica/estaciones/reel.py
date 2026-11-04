"""Estación de reel: escribe el texto hablado, un fragmento por diapositiva, para sincronizar voz e imagen.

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

PALABRAS_MIN = 85
PALABRAS_MAX = 115


class TextoReel(BaseModel):
    fragmentos: list[str] = Field(
        description="Un fragmento hablado por diapositiva, en el mismo orden que las diapositivas"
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
        f"Escribe el texto hablado de un reel vertical de 30 a 45 segundos: entre {PALABRAS_MIN} y "
        f"{PALABRAS_MAX} palabras en total. Devuelve {len(diapositivas)} fragmentos, uno por "
        "diapositiva y en su orden: cada fragmento cuenta la idea de su diapositiva. El primero abre "
        "con un gancho que enganche en la primera frase. El último cierra invitando a la comunidad "
        f"con {WEB}. Tuteo en plural (vosotros), tono de Paulo hablando, sin muletillas de "
        "improvisación, solo lo que dice el guion: no inventes datos ni cifras. Sin emojis ni "
        "indicaciones escénicas: es texto para leer en voz alta."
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
