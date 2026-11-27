"""Cola y programación nocturna. El disparador convierte la hora programada en un run_id."""

import logging
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from dbos import DBOS, ScheduleInput, SetWorkflowID

from fabrica.orquestacion.competencia import descubrir_competencia, vigilar_competencia
from fabrica.orquestacion.eventos import COLA, run_id_para
from fabrica.orquestacion.flujo import corre_la_fabrica
from fabrica.orquestacion.shorts import COLA_SHORTS
from fabrica.orquestacion.video_largo import COLA_VIDEO, buscar_videos
from fabrica.perfiles import ficha
from fabrica.settings import cargar

log = logging.getLogger("fabrica.programacion")
NOMBRE_PROGRAMACION = "fabrica-nocturna"
NOMBRE_BUSQUEDA_VIDEOS = "fabrica-video-largo"
NOMBRE_VIGILANCIA = "fabrica-vigilancia"
NOMBRE_DESCUBRIMIENTO = "fabrica-descubrimiento"
ESPACIO_ENTRE_CORRIDAS_S = 1800


@DBOS.workflow()
def disparador(hora: datetime, contexto: Any) -> None:
    fecha = hora.astimezone(ZoneInfo(cargar().zona_horaria)).date()
    run_id = run_id_para(ficha.activo(), fecha)
    with SetWorkflowID(run_id):
        DBOS.enqueue_workflow(COLA, corre_la_fabrica, run_id, fecha.isoformat())


def aplicar_programacion() -> None:
    """Registra la cola y la programación nocturna. Es idempotente: se puede llamar en cada arranque."""
    ajustes = cargar()
    # Una corrida espera aprobación hasta 7 días y ocuparía una plaza de concurrencia todo ese tiempo,
    # así que no se limita lo que corre a la vez sino cuántas empiezan por periodo: si se lanzan
    # varias corridas seguidas a mano, arrancan escalonadas y no todas a la vez.
    DBOS.register_queue(COLA, limiter={"limit": 1, "period": ESPACIO_ENTRE_CORRIDAS_S})
    # La edición del vídeo largo es pesada (Whisper y el render): de una en una.
    DBOS.register_queue(COLA_VIDEO, concurrency=1)
    # Cada short espera tu aprobación hasta 7 días: sin límite de concurrencia, o bloquearía al siguiente.
    DBOS.register_queue(COLA_SHORTS)
    busqueda: ScheduleInput = {
        "schedule_name": NOMBRE_BUSQUEDA_VIDEOS,
        "workflow_fn": buscar_videos,
        "schedule": ajustes.cron_video_largo,
        "cron_timezone": ajustes.zona_horaria,
        "automatic_backfill": False,
    }
    vigilancia: ScheduleInput = {
        "schedule_name": NOMBRE_VIGILANCIA,
        "workflow_fn": vigilar_competencia,
        "schedule": ajustes.cron_vigilancia,
        "cron_timezone": ajustes.zona_horaria,
        "automatic_backfill": False,
    }
    descubrimiento: ScheduleInput = {
        "schedule_name": NOMBRE_DESCUBRIMIENTO,
        "workflow_fn": descubrir_competencia,
        "schedule": ajustes.cron_descubrimiento,
        "cron_timezone": ajustes.zona_horaria,
        "automatic_backfill": False,
    }
    DBOS.apply_schedules([busqueda, vigilancia, descubrimiento])
    try:
        aplicar_nocturna()
    except Exception:
        log.exception("No se pudo ajustar la programación nocturna al arrancar")


def aplicar_nocturna() -> None:
    """Activa o quita solo la corrida nocturna según el ajuste actual.

    Un fallo (la base, DBOS) se propaga: quien llama tiene que saber que la programación no cambió.
    Quitar una programación que no existe no es un fallo.
    """
    ajustes = cargar()
    if ajustes.corrida_nocturna_activa:
        DBOS.apply_schedules(
            [
                {
                    "schedule_name": NOMBRE_PROGRAMACION,
                    "workflow_fn": disparador,
                    "schedule": ajustes.cron_nocturno,
                    "cron_timezone": ajustes.zona_horaria,
                    "automatic_backfill": False,
                }
            ]
        )
        return
    # La programación guardada de arranques anteriores seguiría disparando: se quita.
    DBOS.delete_schedule(NOMBRE_PROGRAMACION)
