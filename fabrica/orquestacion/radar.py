"""Flujo programado del radar de la competencia: una corrida semanal por perfil.

Es un flujo nuevo e independiente de la corrida: no obliga a subir VERSION_FLUJO."""

import logging
from typing import Any

from dbos import DBOS

from fabrica.llm.consumo import no_reintentar_tope
from fabrica.perfiles import ficha
from fabrica.radar.servicio import correr_radar, enviar_resumen

log = logging.getLogger("fabrica.radar")


@DBOS.step(
    retries_allowed=True, max_attempts=3, interval_seconds=5, should_retry=no_reintentar_tope
)
def radar_paso(perfil: str) -> str:
    """Juzga la semana y manda el resumen al bot del perfil. Devuelve el texto enviado."""
    texto = correr_radar(perfil)
    if not enviar_resumen(perfil, texto):
        log.warning(
            "El perfil %s no tiene bot: el resumen del radar solo queda en el registro", perfil
        )
    return texto


@DBOS.workflow()
def radar_semanal(hora: Any, contexto: Any) -> str:
    """El perfil que corre el radar viaja como contexto de la programación."""
    perfil = ficha.validar_nombre(contexto) if isinstance(contexto, str) else ficha.activo()
    try:
        return radar_paso(perfil)
    except Exception as e:
        log.exception("Falló el radar de la competencia de %s", perfil)
        texto = f"Falló el radar de la competencia de {perfil}: {type(e).__name__}"
        try:
            enviar_resumen(perfil, texto)
        except Exception:
            log.exception("No se pudo avisar del fallo del radar de %s", perfil)
        return texto
