"""Flujos programados de la competencia: vigilar cada madrugada y revisar la lista cada mes.

Un fallo no se pierde: llega por Telegram. Son flujos nuevos, independientes de la corrida, así que
no obligan a subir VERSION_FLUJO.
"""

import logging
from typing import Any

from dbos import DBOS

from fabrica.orquestacion.flujo import enviar_mensaje
from fabrica.settings import cargar
from fabrica.vigilancia.servicio import (
    ENCABEZADO_FALLOS,
    resumen_vigilancia,
    revisar_competidores,
    vigilar_competidores,
)

log = logging.getLogger("fabrica.competencia")


@DBOS.step()
def vigilar_paso() -> str:
    return resumen_vigilancia(vigilar_competidores(cargar()))


@DBOS.step()
def revisar_paso() -> str:
    """Cuentas nuevas por la web y por los enlaces de YouTube, y aviso de las que flojean."""
    return revisar_competidores(cargar())


@DBOS.workflow()
def vigilar_competencia(hora: Any, contexto: Any) -> str:
    try:
        texto = vigilar_paso()
    except Exception as e:
        log.exception("Falló la vigilancia de la competencia")
        texto = f"Falló la vigilancia de la competencia: {type(e).__name__}"
        enviar_mensaje("competencia", texto)
        return texto
    if ENCABEZADO_FALLOS in texto:
        enviar_mensaje("competencia", texto)
    return texto


@DBOS.workflow()
def descubrir_competencia(hora: Any, contexto: Any) -> str:
    try:
        texto = revisar_paso()
    except Exception as e:
        log.exception("Falló la revisión mensual de competidores")
        texto = f"Falló la revisión mensual de competidores: {type(e).__name__}"
    enviar_mensaje("competencia", texto)
    return texto
