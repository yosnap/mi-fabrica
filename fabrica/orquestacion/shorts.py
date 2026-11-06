"""Shorts explicativos del vídeo largo: tras subir el vídeo se eligen ideas, se producen y cada short pasa por
la misma aprobación de Telegram y el mismo envío a SocialBu (borrador) que el reel. Solo encadena pasos."""

import logging
from datetime import UTC, date, datetime
from pathlib import Path

from dbos import DBOS, SetWorkflowID

from fabrica.estado import repositorio as repo
from fabrica.llm.clientes import crear_cliente
from fabrica.orquestacion.eventos import TEMA_APROBACION
from fabrica.orquestacion.flujo import (
    CANCELACIONES,
    _aviso,
    descartar_publicaciones,
    enviar_mensaje,
    enviar_reel,
    enviar_video,
    guardar_aprobacion,
    marcar_estado,
    pedir_aprobacion,
)
from fabrica.publicacion.carrusel import proxima_publicacion
from fabrica.publicacion.destinos import SHORT
from fabrica.publicacion.etiquetado import linea_voz_ia
from fabrica.settings import cargar, modelo_para
from fabrica.shorts.guion import Short, redactar_shorts
from fabrica.shorts.producir import producir_short

log = logging.getLogger("fabrica.shorts")

COLA_SHORTS = "shorts-aprobacion"
FORMATO = "short"


def run_id_short(flujo_id: str, n: int) -> str:
    """`short-<16 hex del vídeo>-<n>`: cabe en el dato del botón de Telegram y no choca con la corrida nocturna."""
    return f"short-{flujo_id.removeprefix('video-largo-')}-{n}"


def _leer(destino: Path, *patrones: str) -> str:
    """Primer fichero que encaje con un patrón. Al archivar, la skill antepone «<nombre> - » a los
    entregables, pero deja `analisis/` con sus nombres."""
    for patron in patrones:
        for ruta in sorted(destino.glob(patron)):
            if ruta.is_file():
                return ruta.read_text(encoding="utf-8")
    return ""


@DBOS.step(retries_allowed=True, max_attempts=2, interval_seconds=30)
def proponer_shorts(destino: str, flujo_id: str) -> list[dict]:
    """Elige las ideas del vídeo y escribe un short de cada una."""
    ajustes = cargar()
    carpeta = Path(destino)
    transcripcion = _leer(
        carpeta, "transcripcion-corregida.txt", "analisis/transcripcion-con-tiempos.txt"
    )
    if not transcripcion:
        raise RuntimeError(f"No hay transcripción del vídeo en {carpeta}")
    capitulos = _leer(carpeta, "* - capitulos-youtube.txt", "capitulos-youtube.txt")
    _, llm = crear_cliente(ajustes)
    shorts = redactar_shorts(llm, modelo_para("texto", ajustes), capitulos, transcripcion)
    return [s.model_dump() for s in shorts]


# La voz cuesta créditos y el vídeo se reutiliza si ya existe: se reintenta poco y la voz guardada se conserva.
@DBOS.step(retries_allowed=True, max_attempts=2, interval_seconds=30)
def producir_short_paso(run_id: str, short: dict) -> dict:
    # Los artefactos referencian la corrida: tiene que existir antes de registrar el vídeo.
    repo.crear_run(run_id, date.today())
    r = producir_short(run_id, Short(**short), cargar())
    return {
        "ruta": str(r.ruta),
        "duracion": r.duracion,
        "caracteres_voz": r.caracteres_voz,
        "avisos": r.avisos,
        "titulo": r.titulo,
    }


@DBOS.step(retries_allowed=True, max_attempts=5, interval_seconds=5, backoff_rate=2)
def registrar_short(run_id: str) -> None:
    repo.crear_run(run_id, date.today())


@DBOS.step(retries_allowed=True, max_attempts=3, interval_seconds=5)
def guardar_textos_short(run_id: str, titulo: str) -> None:
    texto = f"{titulo}\n\n{linea_voz_ia()}"
    for red in SHORT:
        repo.guardar_texto_publicacion(run_id, red, FORMATO, texto)


@DBOS.step(retries_allowed=True, max_attempts=2, interval_seconds=60)
def publicar_short(run_id: str) -> dict | None:
    ajustes = cargar()
    publicar_en = proxima_publicacion(
        datetime.now(UTC), ajustes.hora_publicacion, ajustes.zona_horaria
    )
    return enviar_reel(run_id, ajustes, publicar_en, FORMATO, SHORT, borrador=True)


@DBOS.workflow()
def aprobar_short(run_id: str, titulo: str, ruta: str, duracion: float) -> str:
    """Espera tu decisión sobre un short ya producido y, si lo apruebas, lo deja como borrador en SocialBu."""
    try:
        return _aprobar(run_id, titulo, ruta, duracion)
    except CANCELACIONES:
        raise
    except Exception as e:
        log.error("El short %s falló: %s: %s", run_id, type(e).__name__, e)
        _aviso(
            enviar_mensaje, run_id, f"El short {run_id} falló: {type(e).__name__}: {str(e)[:300]}"
        )
        raise


def _aprobar(run_id: str, titulo: str, ruta: str, duracion: float) -> str:
    registrar_short(run_id)
    guardar_textos_short(run_id, titulo)
    _aviso(
        enviar_video,
        run_id,
        ruta,
        f"Short: {titulo} ({int(duracion)} s). Se envía a SocialBu solo si lo apruebas.",
    )
    marcar_estado(run_id, "esperando_aprobacion")
    _aviso(
        pedir_aprobacion,
        run_id,
        f"Short del vídeo largo: {titulo}\nYouTube Shorts y TikTok, como borrador en SocialBu.",
        False,
    )
    mensaje = DBOS.recv(TEMA_APROBACION, timeout_seconds=cargar().dias_caducidad_aprobacion * 86400)
    if mensaje is None:
        guardar_aprobacion(run_id, "caducado", "sistema", None)
        marcar_estado(run_id, "caducada", terminado=True)
        return "caducada"
    decision = mensaje["decision"]
    guardar_aprobacion(run_id, decision, mensaje.get("canal", "desconocido"), mensaje.get("por"))
    if decision != "aprobado":
        descartar_publicaciones(run_id)
        marcar_estado(run_id, "archivada", terminado=True)
        return decision
    marcar_estado(run_id, "publicando")
    pub = publicar_short(run_id) or {"ok": [], "fallidas": {}, "inciertas": []}
    texto = f"Short en SocialBu: {', '.join(pub['ok']) or 'ninguna red'}."
    if pub["fallidas"]:
        texto += " Fallaron: " + "; ".join(f"{r} ({e})" for r, e in pub["fallidas"].items())
    if pub["inciertas"]:
        texto += " Resultado incierto, revisadlo en SocialBu antes de reenviar: " + ", ".join(
            pub["inciertas"]
        )
    _aviso(enviar_mensaje, run_id, texto)
    marcar_estado(
        run_id,
        "fallida" if not pub["ok"] and (pub["fallidas"] or pub["inciertas"]) else "completada",
        terminado=True,
    )
    return decision


def generar_shorts(destino: str, flujo_id: str) -> int:
    """Produce los shorts del vídeo y deja cada uno esperando aprobación. Devuelve cuántos quedaron.
    Un short que falla no impide los demás; el vídeo largo ya está subido."""
    propuestos = proponer_shorts(destino, flujo_id)
    listos = 0
    for n, short in enumerate(propuestos, 1):
        run_id = run_id_short(flujo_id, n)
        try:
            r = producir_short_paso(run_id, short)
        except CANCELACIONES:
            raise
        except Exception as e:  # noqa: BLE001 - un short fallido no tumba los demás
            log.warning("No se pudo producir el short %s: %s: %s", run_id, type(e).__name__, e)
            _aviso(
                enviar_mensaje,
                run_id,
                f"El short {n} del vídeo largo no se ha podido producir ({type(e).__name__}).",
            )
            continue
        with SetWorkflowID(run_id):
            DBOS.enqueue_workflow(
                COLA_SHORTS, aprobar_short, run_id, r["titulo"], r["ruta"], r["duracion"]
            )
        listos += 1
    return listos
