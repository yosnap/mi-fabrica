"""Cola y programación nocturna. El disparador convierte la hora programada en un run_id."""

from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from dbos import DBOS, ScheduleInput, SetWorkflowID

from fabrica.orquestacion.eventos import COLA, run_id_para
from fabrica.orquestacion.flujo import corre_la_fabrica
from fabrica.settings import cargar

NOMBRE_PROGRAMACION = "fabrica-nocturna"
ESPACIO_ENTRE_CORRIDAS_S = 1800


@DBOS.workflow()
def disparador(hora: datetime, contexto: Any) -> None:
    fecha = hora.astimezone(ZoneInfo(cargar().zona_horaria)).date()
    run_id = run_id_para(fecha)
    with SetWorkflowID(run_id):
        DBOS.enqueue_workflow(COLA, corre_la_fabrica, run_id, fecha.isoformat())


def aplicar_programacion() -> None:
    """Registra la cola y la programación nocturna. Es idempotente: se puede llamar en cada arranque."""
    ajustes = cargar()
    # Una corrida espera aprobación hasta 7 días y ocuparía una plaza de concurrencia todo ese tiempo,
    # así que no se limita lo que corre a la vez sino cuántas empiezan por periodo: si se lanzan
    # varias corridas seguidas a mano, arrancan escalonadas y no todas a la vez.
    DBOS.register_queue(COLA, limiter={"limit": 1, "period": ESPACIO_ENTRE_CORRIDAS_S})
    entrada: ScheduleInput = {
        "schedule_name": NOMBRE_PROGRAMACION,
        "workflow_fn": disparador,
        "schedule": ajustes.cron_nocturno,
        "cron_timezone": ajustes.zona_horaria,
        "automatic_backfill": False,  # los días en que el servicio estuvo parado no se recuperan,
    }
    DBOS.apply_schedules([entrada])
