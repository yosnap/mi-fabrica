"""Flujo del vídeo largo: detecta lo que dejas en la carpeta vigilada, lo edita de madrugada con la skill
`directos-codeia`, lo sube a YouTube como privado y te avisa por Telegram. Solo encadena pasos."""

import logging
from pathlib import Path
from typing import Any

from dbos import DBOS, SetWorkflowID
from dbos._error import DBOSAwaitedWorkflowCancelledError, DBOSWorkflowCancelledError

from fabrica.llm.clientes import crear_cliente
from fabrica.orquestacion.flujo import enviar_mensaje
from fabrica.orquestacion.shorts import generar_shorts
from fabrica.settings import cargar, modelo_para
from fabrica.video_largo import proceso
from fabrica.video_largo.carpeta import candidatos, id_flujo, nombre_valido
from fabrica.video_largo.ficha import Ficha

log = logging.getLogger("fabrica.video_largo")

COLA_VIDEO = "video-largo"
CANCELACIONES = (DBOSWorkflowCancelledError, DBOSAwaitedWorkflowCancelledError)
# Orden de la skill: primero el análisis, que alimenta el mapa; después el montaje y la exportación.
PASOS_ANALISIS = ("silencios", "transcribir", "corregir", "texto")
PASOS_MONTAJE = (
    "montar",
    "revisar",
    "zoom",
    "intro",
    "subtitulos",
    "sensibles",
    "cortar-sensibles",
    "exportar",
)

# Los pasos de la skill se pueden repetir: si el servicio se reinicia a medias, se retoma el que no acabó.
paso_repetible = DBOS.step(retries_allowed=True, max_attempts=2, interval_seconds=60)


@DBOS.step()
def listar_videos() -> list[tuple[str, str]]:
    """(ruta, identificador del flujo) de cada vídeo listo en la carpeta vigilada. El identificador va
    vacío si el nombre no se puede procesar y hay que renombrar el fichero."""
    return [
        (str(v), id_flujo(v) if nombre_valido(v.name) else "")
        for v in candidatos(cargar().video_largo_dir)
    ]


@DBOS.workflow()
def buscar_videos(hora: Any, contexto: Any) -> int:
    """Disparado a la hora programada: encola la edición de cada vídeo nuevo."""
    encontrados = listar_videos()
    for ruta, flujo_id in encontrados:
        if not flujo_id:
            enviar_mensaje(
                "video-largo",
                f"No edito {Path(ruta).name}: su nombre no puede ser «video» más números (es el de "
                "Zoom) ni llevar $ ` \" ' \\ ; & | < > * ? ! # { } [ ] ( ) ~. Renómbralo y se "
                "editará la próxima noche.",
            )
            continue
        with SetWorkflowID(flujo_id):
            DBOS.enqueue_workflow(COLA_VIDEO, procesar_video_largo, ruta)
    return len([f for _, f in encontrados if f])


@paso_repetible
def preparar_paso(ruta: str) -> None:
    proceso.preparar(cargar(), Path(ruta))


@paso_repetible
def paso_skill(ruta: str, nombre: str) -> None:
    proceso.paso(cargar(), Path(ruta), nombre)


@paso_repetible
def mapa_paso(ruta: str) -> None:
    ajustes = cargar()
    _, llm = crear_cliente(ajustes)
    proceso.crear_mapa(ajustes, llm, modelo_para("texto", ajustes), Path(ruta))


@paso_repetible
def ficha_paso(ruta: str) -> dict:
    ajustes = cargar()
    _, llm = crear_cliente(ajustes)
    return proceso.crear_ficha(ajustes, llm, modelo_para("texto", ajustes), Path(ruta)).model_dump()


@paso_repetible
def miniatura_paso(ruta: str, ficha: dict) -> str:
    ajustes = cargar()
    _, llm = crear_cliente(ajustes)
    modelo = modelo_para("texto", ajustes)
    return str(proceso.crear_miniatura(ajustes, llm, modelo, Path(ruta), Ficha(**ficha)))


# Sin reintentos automáticos: si falla después de subir, repetir crearía un segundo vídeo en YouTube.
@DBOS.step()
def subir_paso(ruta: str, titulo: str, miniatura: str) -> str:
    """Sube a YouTube como privado, archiva y devuelve el texto del aviso."""
    resultado = proceso.publicar(
        cargar(), Path(ruta), titulo, Path(miniatura) if miniatura else None
    )
    return proceso.aviso(resultado)


def _miniatura_no_fatal(ruta: str, ficha: dict) -> str:
    """Sin miniatura el vídeo se sube igual y la pones tú al revisarlo."""
    try:
        return miniatura_paso(ruta, ficha)
    except CANCELACIONES:
        raise
    except Exception as e:  # noqa: BLE001 - la miniatura es opcional: nunca tumba el vídeo ya editado
        log.warning("No se pudo crear la miniatura de %s: %s: %s", ruta, type(e).__name__, e)
        return ""


@DBOS.step()
def destino_paso(ruta: str) -> str:
    """Dónde quedará archivado el vídeo; hay que calcularlo antes de subirlo, porque el original se mueve."""
    return str(proceso.destino_de(cargar(), Path(ruta)))


@DBOS.step()
def shorts_activos_paso() -> bool:
    """Si los shorts están activados. Se lee dentro de un paso para que quede registrado: cambiar el
    interruptor del panel con el vídeo a medias no cambia el camino que sigue al recuperarse."""
    return cargar().shorts_automaticos


def _shorts_no_fatal(destino: str, flujo_id: str) -> None:
    """Los shorts son un extra: el vídeo largo ya está subido y avisado, así que un fallo solo se anota."""
    if not shorts_activos_paso():
        log.info("Shorts automáticos desactivados: no se producen los de %s", destino)
        return
    try:
        generar_shorts(destino, flujo_id)
    except CANCELACIONES:
        raise
    except Exception as e:  # noqa: BLE001 - los shorts son opcionales: nunca tumban el vídeo ya publicado
        log.warning(
            "No se pudieron producir los shorts de %s: %s: %s", destino, type(e).__name__, e
        )
        try:
            enviar_mensaje(
                flujo_id, f"No se han podido producir los shorts del vídeo ({type(e).__name__})."
            )
        except Exception:
            log.exception("No se pudo avisar del fallo de los shorts por Telegram")


@DBOS.workflow()
def procesar_video_largo(ruta: str) -> str:
    flujo_id = DBOS.workflow_id or id_flujo(Path(ruta))
    try:
        return _procesar(ruta, flujo_id)
    except CANCELACIONES:
        raise
    except Exception as e:
        log.error("La edición de %s falló: %s: %s", ruta, type(e).__name__, e)
        try:
            enviar_mensaje(
                flujo_id,
                f"La edición del vídeo largo {Path(ruta).name} falló: {type(e).__name__}: "
                f"{str(e)[:300]}\nEl vídeo sigue en la carpeta. Antes de repetirlo, mira en YouTube "
                "si ya se subió una copia privada. Para repetir: fabrica video-largo encargar <ruta>",
            )
        except Exception:  # no se pierde el error original por no poder avisar
            log.exception("No se pudo avisar del fallo por Telegram")
        raise


def _procesar(ruta: str, flujo_id: str) -> str:
    preparar_paso(ruta)
    for nombre in PASOS_ANALISIS:
        paso_skill(ruta, nombre)
    mapa_paso(ruta)
    for nombre in PASOS_MONTAJE:
        paso_skill(ruta, nombre)
    ficha = ficha_paso(ruta)
    miniatura = _miniatura_no_fatal(ruta, ficha)
    destino = destino_paso(ruta)
    texto = subir_paso(ruta, ficha["titulo"], miniatura)
    try:
        enviar_mensaje(flujo_id, texto)
    except Exception:
        log.exception("No se pudo avisar por Telegram de %s", ruta)
    _shorts_no_fatal(destino, flujo_id)
    return texto
