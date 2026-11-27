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
def radar_correr_paso(perfil: str) -> str:
    """Lee, juzga y guarda. Devuelve el texto del resumen."""
    return correr_radar(perfil)


@DBOS.step(retries_allowed=True, max_attempts=3, interval_seconds=5)
def radar_enviar_paso(perfil: str, texto: str) -> bool:
    """Manda el resumen al bot del perfil. Un fallo al enviar no repite la corrida: su resultado ya
    está guardado en el paso anterior."""
    enviado = enviar_resumen(perfil, texto)
    if not enviado:
        log.warning(
            "El perfil %s no tiene bot: el resumen del radar solo queda en el registro", perfil
        )
    return enviado


@DBOS.workflow()
def radar_semanal(hora: Any, contexto: Any) -> str:
    """El perfil que corre el radar viaja como contexto de la programación."""
    perfil = ficha.validar_nombre(contexto) if isinstance(contexto, str) else ficha.activo()
    try:
        texto = radar_correr_paso(perfil)
        radar_enviar_paso(perfil, texto)
        return texto
    except Exception as e:
        log.exception("Falló el radar de la competencia de %s", perfil)
        texto = f"Falló el radar de la competencia de {perfil}: {type(e).__name__}"
        try:
            enviar_resumen(perfil, texto)
        except Exception:
            log.exception("No se pudo avisar del fallo del radar de %s", perfil)
        return texto
