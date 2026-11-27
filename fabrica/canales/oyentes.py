"""Manejadores del bot de un perfil: solo actúan sobre lo que es de ese perfil."""

import logging
import re
from collections.abc import Callable

from fabrica.canales.telegram import DecisionAjena
from fabrica.orquestacion.eventos import TEMA_APROBACION, mensaje_aprobacion, perfil_de_run_id
from fabrica.perfiles import ficha

log = logging.getLogger("fabrica.oyentes")

_MOTIVO = re.compile(r"Rechazado (\S+)\. ¿Qué ha fallado\?")


def _enviar_a_dbos(run_id: str, mensaje: dict[str, str]) -> None:
    from dbos import DBOS

    DBOS.send(run_id, mensaje, TEMA_APROBACION)


def manejadores_de(
    perfil: str,
    enviar: Callable[[str, dict[str, str]], None] = _enviar_a_dbos,
) -> tuple[Callable, Callable, Callable, Callable]:
    """(reenviar, decidir_competidor, decidir_idea, registrar_motivo) del bot de `perfil`."""

    def reenviar(run_id: str, decision: str, nombre: str) -> None:
        if perfil_de_run_id(run_id) != perfil:
            log.warning("El bot de %s rechaza una decisión de otro perfil", perfil)
            raise DecisionAjena(f"{run_id} no es del perfil {perfil}")
        enviar(run_id, mensaje_aprobacion(decision, nombre, "telegram"))

    def decidir_competidor(competidor_id: int, decision: str) -> bool:
        from fabrica.vigilancia import repositorio as competencia

        with ficha.en_perfil(perfil):
            if competencia.decidir(competidor_id, decision):
                return True
            if competencia.es_de_otro_perfil(competidor_id):
                raise DecisionAjena(f"El competidor {competidor_id} no es del perfil {perfil}")
            return False

    def decidir_idea(idea_id: int, decision: str) -> bool:
        from fabrica.ideas import repositorio as ideas

        with ficha.en_perfil(perfil):
            if ideas.decidir(idea_id, decision):
                return True
            if ideas.es_de_otro_perfil(idea_id):
                raise DecisionAjena(f"La idea {idea_id} no es del perfil {perfil}")
            return False

    def registrar_motivo(texto: str, citado: str) -> str | None:
        from fabrica.estado import repositorio as estado

        m = _MOTIVO.match(citado)
        if m is None or perfil_de_run_id(m.group(1)) != perfil:
            return None
        if not estado.guardar_motivo(m.group(1), texto):
            return None
        return f"Anotado para {m.group(1)}. Lo tendré en cuenta en los próximos guiones."

    return reenviar, decidir_competidor, decidir_idea, registrar_motivo
