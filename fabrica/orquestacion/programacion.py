"""Cola y programación nocturna. El disparador convierte la hora programada en un run_id."""

import logging
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from dbos import DBOS, ScheduleInput, SetWorkflowID

from fabrica.canales.bots import bot_para_avisos
from fabrica.orquestacion.competencia import descubrir_competencia, vigilar_competencia
from fabrica.orquestacion.eventos import COLA, run_id_para
from fabrica.orquestacion.flujo import corre_la_fabrica
from fabrica.orquestacion.radar import radar_semanal
from fabrica.orquestacion.shorts import COLA_SHORTS
from fabrica.orquestacion.video_largo import COLA_VIDEO, buscar_videos
from fabrica.perfiles import ficha
from fabrica.perfiles.claves import perfiles_con_bot
from fabrica.settings import cargar

log = logging.getLogger("fabrica.programacion")
# Programación única de antes de los perfiles: se borra al arrancar.
NOMBRE_PROGRAMACION_ANTIGUA = "fabrica-nocturna"
NOMBRE_BUSQUEDA_VIDEOS = "fabrica-video-largo"
NOMBRE_VIGILANCIA = "fabrica-vigilancia"
NOMBRE_DESCUBRIMIENTO = "fabrica-descubrimiento"
ESPACIO_ENTRE_CORRIDAS_S = 1800


@DBOS.workflow()
def disparador(hora: datetime, contexto: Any) -> None:
    """Encola la corrida de la noche del perfil que lleva la programación como contexto."""
    perfil = ficha.validar_nombre(contexto) if isinstance(contexto, str) else ficha.activo()
    fecha = hora.astimezone(ZoneInfo(cargar().zona_horaria)).date()
    run_id = run_id_para(perfil, fecha)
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
    try:
        aplicar_radar()
    except Exception:
        log.exception("No se pudo ajustar la programación del radar al arrancar")


PREFIJO_NOCTURNA = "fabrica-nocturna-"


def nombre_nocturna(perfil: str) -> str:
    return f"{PREFIJO_NOCTURNA}{ficha.validar_nombre(perfil)}"


def aplicar_nocturna() -> None:
    """Deja la corrida nocturna de cada perfil con bot según el ajuste actual.

    Solo se programa un perfil con bot (token y chat): sin él nadie podría aprobar la corrida. Un
    perfil sin servicio de publicación también produce; lo aprobado se queda en sus artefactos.
    Cada perfil tiene su programación y todas encolan en `COLA`: el fallo de un perfil no frena a
    los demás. Se borran las programaciones `fabrica-nocturna-<perfil>` que ya no correspondan
    (perfil sin bot, borrado o con la nocturna apagada). Si alguna no se pudo ajustar (la base,
    DBOS) se lanza un error al final: quien llama tiene que saber que la programación no cambió.
    Quitar una programación que no existe no es un fallo.
    """
    ajustes = cargar()
    # La programación única de arranques anteriores seguiría disparando: se quita siempre.
    DBOS.delete_schedule(NOMBRE_PROGRAMACION_ANTIGUA)
    con_bot = perfiles_con_bot() if ajustes.corrida_nocturna_activa else []
    deseadas = {nombre_nocturna(p): p for p in con_bot}
    existentes = {
        s["schedule_name"] for s in DBOS.list_schedules(schedule_name_prefix=PREFIJO_NOCTURNA)
    }
    existentes.update(nombre_nocturna(p) for p in ficha.perfiles_con_ficha())
    fallos: list[str] = []
    for nombre in sorted(existentes - deseadas.keys()):
        try:
            DBOS.delete_schedule(nombre)
        except Exception:
            log.exception("No se pudo quitar la programación %s", nombre)
            fallos.append(nombre)
    for nombre, perfil in deseadas.items():
        try:
            DBOS.apply_schedules(
                [
                    {
                        "schedule_name": nombre,
                        "workflow_fn": disparador,
                        "schedule": ajustes.cron_nocturno,
                        "cron_timezone": ajustes.zona_horaria,
                        "context": perfil,
                        "automatic_backfill": False,
                    }
                ]
            )
        except Exception:
            log.exception("No se pudo ajustar la programación nocturna de %s", perfil)
            fallos.append(perfil)
    if fallos:
        raise RuntimeError(f"Programación nocturna sin ajustar en: {', '.join(fallos)}")


PREFIJO_RADAR = "radar-semanal-"


def nombre_radar(perfil: str) -> str:
    return f"{PREFIJO_RADAR}{ficha.validar_nombre(perfil)}"


def _cron_radar(perfil: str) -> str | None:
    """Cron del radar del perfil si lo tiene activo; None si no hay bloque o está apagado.

    Lanza `FichaInvalida` si la ficha o su bloque `[radar]` están mal escritos."""
    config = ficha.cargar(perfil).radar
    return config.cron if config is not None and config.activo else None


def _avisar_ficha_invalida(perfil: str, error: Exception) -> None:
    """Un `perfil.toml` roto no quita la programación del radar: se conserva y se avisa."""
    log.error(
        "La ficha de %s no es válida: se conserva la programación de su radar: %s", perfil, error
    )
    try:
        bot = bot_para_avisos(perfil)
        if bot is not None:
            bot.enviar_texto(
                f"La ficha de {perfil} no es válida y el radar sigue con la programación anterior: {error}"
            )
    except Exception:
        log.exception("No se pudo avisar al bot de %s de su ficha inválida", perfil)


def aplicar_radar() -> None:
    """Deja la programación semanal del radar de cada perfil con bot y `[radar] activo = true`.

    Se borran las `radar-semanal-<perfil>` que ya no correspondan (perfil sin bot, borrado o con el
    radar apagado). Como en la nocturna, si alguna no se pudo ajustar se lanza un error al final."""
    ajustes = cargar()
    deseadas: dict[str, tuple[str, str]] = {}
    conservadas: set[str] = set()
    for perfil in perfiles_con_bot():
        try:
            cron = _cron_radar(perfil)
        except ficha.FichaInvalida as e:
            conservadas.add(nombre_radar(perfil))
            _avisar_ficha_invalida(perfil, e)
            continue
        if cron is not None:
            deseadas[nombre_radar(perfil)] = (perfil, cron)
    existentes = {
        s["schedule_name"] for s in DBOS.list_schedules(schedule_name_prefix=PREFIJO_RADAR)
    }
    existentes.update(nombre_radar(p) for p in ficha.perfiles_con_ficha())
    fallos: list[str] = []
    for nombre in sorted(existentes - deseadas.keys() - conservadas):
        try:
            DBOS.delete_schedule(nombre)
        except Exception:
            log.exception("No se pudo quitar la programación %s", nombre)
            fallos.append(nombre)
    for nombre, (perfil, cron) in deseadas.items():
        try:
            DBOS.apply_schedules(
                [
                    {
                        "schedule_name": nombre,
                        "workflow_fn": radar_semanal,
                        "schedule": cron,
                        "cron_timezone": ajustes.zona_horaria,
                        "context": perfil,
                        "automatic_backfill": False,
                    }
                ]
            )
        except Exception:
            log.exception("No se pudo ajustar la programación del radar de %s", perfil)
            fallos.append(perfil)
    if fallos:
        raise RuntimeError(f"Radar sin programar en: {', '.join(fallos)}")
