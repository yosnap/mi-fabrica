"""Fuentes de señales: comentarios de los vídeos de la competencia y búsquedas web de necesidades."""

import logging

from pydantic import BaseModel, Field

from fabrica.busqueda import Buscador
from fabrica.llm.clientes import ClienteLLM
from fabrica.perfil import NICHO, PERFIL
from fabrica.senales.modelos import Bruta

log = logging.getLogger("fabrica.senales")

MAX_CONSULTAS = 6


class Consultas(BaseModel):
    consultas: list[str] = Field(
        description="Búsquedas web en español, como las escribiría esa persona"
    )


def consultas_de_necesidad(llm: ClienteLLM, modelo: str) -> list[str]:
    prompt = (
        f"{PERFIL}\n\nNicho: {NICHO}.\n\n"
        f"Propón {MAX_CONSULTAS} búsquedas web para encontrar a personas que expresan una necesidad "
        "real en ese nicho: quien pregunta cómo automatizar algo con IA, quien busca a alguien que le "
        "construya, mantenga o ajuste una aplicación o una automatización, y quien se queja de "
        "problemas al programar con asistentes de IA. Mezcla foros, comunidades y preguntas "
        "frecuentes; escríbelas como las escribiría esa persona, no como un anuncio."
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
