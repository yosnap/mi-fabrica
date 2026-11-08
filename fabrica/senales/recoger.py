"""Fuentes de señales: comentarios de los vídeos de la competencia y búsquedas web de necesidades."""

import logging

from pydantic import BaseModel, Field

from fabrica.busqueda import Buscador
from fabrica.llm.clientes import ClienteLLM
from fabrica.perfil import NICHO, PERFIL
from fabrica.senales.modelos import Bruta

log = logging.getLogger("fabrica.senales")

MAX_CONSULTAS = 8
SITIOS = (
    "community.n8n.io",
    "community.make.com",
    "reddit.com",
    "forocoches.com",
    "stackoverflow.com",
)


class Consultas(BaseModel):
    consultas: list[str] = Field(description="Búsquedas web, como las escribiría esa persona")


def consultas_de_necesidad(llm: ClienteLLM, modelo: str) -> list[str]:
    prompt = (
        f"{PERFIL}\n\nNicho: {NICHO}.\n\n"
        f"Propón {MAX_CONSULTAS} búsquedas web para encontrar a personas que piden ayuda real en ese "
        "nicho. Al menos la mitad deben buscar a quien PIDE QUE LE HAGAN algo, en español: «busco "
        "persona para construir un agente de IA», «necesito freelance que automatice…», «alguien que me "
        "ayude a mantener mi app hecha con IA», «cuánto cuesta que me automaticen…». Las demás, a quien "
        "se queja o pregunta cómo hacer algo con asistentes de IA para programar. Puedes acotar "
        f"alguna con un sitio, por ejemplo site:{SITIOS[0]} o site:{SITIOS[1]} (comunidades donde se "
        f"piden trabajos y dudas), de esta lista: {', '.join(SITIOS)}. Escríbelas como las escribiría "
        "esa persona, no como un anuncio ni como un titular de prensa."
    )
    return llm.estructurado(prompt, Consultas, modelo).consultas[:MAX_CONSULTAS]


def desde_web(buscador: Buscador, consultas: list[str]) -> list[Bruta]:
    """Resultados únicos por URL; una consulta que falla no tumba las demás."""
    vistos: dict[str, Bruta] = {}
    for c in consultas:
        try:
            for r in buscador.buscar(c):
                vistos.setdefault(
                    r.url,
                    Bruta(
                        fuente="web",
                        id_externo=r.url,
                        url=r.url,
                        texto=f"{r.titulo}. {r.resumen}".strip(),
                        origen=c[:140],
                    ),
                )
        except Exception as e:  # noqa: BLE001 - el buscador puede fallar de muchas formas
            log.warning("Búsqueda sin resultados (%s): %s", type(e).__name__, c)
    return list(vistos.values())
