"""Páginas de corridas, publicaciones y piezas vigiladas; y la decisión de aprobar o rechazar una corrida."""

import logging
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates

from fabrica.orquestacion.eventos import DECISIONES, TEMA_APROBACION, mensaje_aprobacion
from fabrica.panel import consultas
from fabrica.panel.lectura import Lecturas
from fabrica.settings import Settings

log = logging.getLogger("fabrica.panel")

RUN_ID = re.compile(r"^[A-Za-z0-9_-]{1,80}$")
ESTADO_ESPERA = "esperando_aprobacion"
# Solo se sirven estos tipos de fichero; el PDF se descarga en vez de abrirse en la propia página.
TIPOS_ARCHIVO = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".mp4": "video/mp4",
    ".pdf": "application/pdf",
}
ETIQUETAS_DECISION = {
    "aprobado": "Aprobar",
    "aprobado_sin_video": "Aprobar sin el vídeo",
    "rechazado": "Rechazar",
}
AVISOS = {
    "enviada": ("ok", "Decisión enviada. La corrida seguirá su curso en unos segundos."),
    "noespera": ("error", "Esta corrida no está esperando aprobación."),
    "sinflujo": (
        "error",
        (
            "El flujo de esta corrida ya no está activo, así que no puede recibir la decisión. "
            "Se puede archivar con la terminal."
        ),
    ),
    "error": ("error", "No se pudo enviar la decisión. Inténtalo de nuevo en un momento."),
}
ESTADOS_PUBLICACION = (
    "esperando_aprobacion",
    "borrador",
    "programada",
    "publicada",
    "fallida",
    "cancelada",
)


def _flujo_activo(run_id: str) -> bool:
    from dbos import DBOS

    try:
        return DBOS.retrieve_workflow(run_id).get_status().status == "PENDING"
    except Exception:  # noqa: BLE001 - sin el flujo no hay a quién enviarle la decisión
        return False


def _enviar(run_id: str, decision: str) -> None:
    from dbos import DBOS

    DBOS.send(run_id, mensaje_aprobacion(decision, "paulo", "panel"), TEMA_APROBACION)


@dataclass
class OperacionesCorridas:
    """Lo que el panel lee y puede hacer con las corridas; los tests lo sustituyen sin tocar la base."""

    lista: Callable[[int], tuple[list[dict], int]] = consultas.corridas
    detalle: Callable[[str], dict | None] = consultas.corrida
    archivo: Callable[[str, int], tuple[str, str] | None] = consultas.archivo
    publicaciones: Callable[[str | None, int], tuple[list[dict], int, dict[str, int]]] = (
        consultas.publicaciones
    )
    piezas: Callable[[int], tuple[list[dict], int]] = consultas.piezas
    flujo_activo: Callable[[str], bool] = _flujo_activo
    enviar: Callable[[str, str], None] = _enviar
    lecturas: Lecturas = field(default_factory=Lecturas)


def _pagina(valor: str | None) -> int:
    try:
        return min(max(int(valor or 1), 1), 10_000)
    except ValueError:
        return 1


def _ruta_segura(base: Path, relativa: str) -> Path | None:
    """El fichero solo cuenta si queda dentro de la carpeta de artefactos (sin `..` ni enlaces que salgan)."""
    raiz = base.resolve()
    destino = (raiz / relativa).resolve()
    return destino if destino.is_relative_to(raiz) and destino.is_file() else None


def crear_router(
    plantillas: Jinja2Templates, ajustes: Callable[[], Settings], op: OperacionesCorridas
) -> APIRouter:
    r = APIRouter()

    def leer(clave, f):
        return op.lecturas.obtener(clave, f)

    def pagina(request: Request, nombre: str, activa: str, **contexto):
        return plantillas.TemplateResponse(request, nombre, {"pagina": activa, **contexto})

    @r.get("/corridas", response_class=HTMLResponse)
    def lista(request: Request):
        n = _pagina(request.query_params.get("pagina"))
        try:
            filas, total = leer(("corridas", n), lambda: op.lista(n))
            error = None
        except Exception as e:  # noqa: BLE001
            log.warning("El panel no pudo leer las corridas: %s", e)
            filas, total, error = [], 0, "No se han podido leer las corridas."
        return pagina(
            request,
            "corridas.html",
            "corridas",
            filas=filas,
            error=error,
            n=n,
            total=total,
            por_pagina=consultas.POR_PAGINA,
        )

    @r.get("/corridas/{run_id}", response_class=HTMLResponse)
    def detalle(request: Request, run_id: str):
        if not RUN_ID.match(run_id):
            return HTMLResponse("No existe esa corrida.", status_code=404)
        try:
            datos = leer(("corrida", run_id), lambda: op.detalle(run_id))
        except Exception as e:  # noqa: BLE001
            log.warning("El panel no pudo leer la corrida %s: %s", run_id, e)
            return pagina(
                request,
                "corrida.html",
                "corridas",
                c=None,
                error="No se ha podido leer la corrida.",
            )
        if datos is None:
            return HTMLResponse("No existe esa corrida.", status_code=404)
        esperando = datos["estado"] == ESTADO_ESPERA
        return pagina(
            request,
            "corrida.html",
            "corridas",
            c=datos,
            error=None,
            aviso=AVISOS.get(request.query_params.get("aviso", "")),
            esperando=esperando,
            etiquetas=ETIQUETAS_DECISION,
            modo=ajustes().publicacion_modo,
        )

    @r.get("/corridas/{run_id}/archivos/{archivo_id}")
    def descargar(run_id: str, archivo_id: int):
        if not RUN_ID.match(run_id):
            return Response("No existe.", status_code=404)
        try:
            fila = op.archivo(run_id, archivo_id)
        except Exception:  # noqa: BLE001
            return Response("No se ha podido leer.", status_code=503)
        ruta = _ruta_segura(ajustes().artefactos_dir, fila[1]) if fila else None
        tipo = TIPOS_ARCHIVO.get(ruta.suffix.lower()) if ruta else None
        if ruta is None or tipo is None:
            return Response("No existe.", status_code=404)
        cabeceras = (
            {"Content-Disposition": f'attachment; filename="{ruta.name}"'}
            if tipo == "application/pdf"
            else {}
        )
        return FileResponse(ruta, media_type=tipo, headers=cabeceras)

    @r.get("/corridas/{run_id}/decision/{decision}", response_class=HTMLResponse)
    def confirmar(request: Request, run_id: str, decision: str):
        if decision not in DECISIONES or not RUN_ID.match(run_id):
            return HTMLResponse("No existe esa acción.", status_code=404)
        return pagina(
            request,
            "decision.html",
            "corridas",
            run_id=run_id,
            decision=decision,
            etiqueta=ETIQUETAS_DECISION[decision],
            modo=ajustes().publicacion_modo,
        )

    @r.post("/corridas/{run_id}/decision/{decision}")
    def decidir(run_id: str, decision: str) -> Response:
        if decision not in DECISIONES or not RUN_ID.match(run_id):
            return Response("No existe esa acción.", status_code=404)

        def volver(codigo: str) -> RedirectResponse:
            return RedirectResponse(f"/corridas/{run_id}?aviso={codigo}", status_code=303)

        try:
            datos = op.detalle(run_id)
            if datos is None or datos["estado"] != ESTADO_ESPERA:
                return volver("noespera")
            if not op.flujo_activo(run_id):
                return volver("sinflujo")
            op.enviar(run_id, decision)
        except Exception:
            log.exception("No se pudo enviar la decisión de %s", run_id)
            return volver("error")
        op.lecturas.invalidar()
        return volver("enviada")

    @r.get("/publicaciones", response_class=HTMLResponse)
    def publicaciones(request: Request):
        estado = request.query_params.get("estado")
        estado = estado if estado in ESTADOS_PUBLICACION else None
        n = _pagina(request.query_params.get("pagina"))
        try:
            filas, total, por_estado = leer(("pub", estado, n), lambda: op.publicaciones(estado, n))
            error = None
        except Exception as e:  # noqa: BLE001
            log.warning("El panel no pudo leer las publicaciones: %s", e)
            filas, total, por_estado, error = [], 0, {}, "No se han podido leer las publicaciones."
        return pagina(
            request,
            "publicaciones.html",
            "publicaciones",
            filas=filas,
            total=total,
            por_estado=por_estado,
            estado=estado,
            estados=ESTADOS_PUBLICACION,
            error=error,
            n=n,
            por_pagina=consultas.POR_PAGINA,
        )

    @r.get("/piezas", response_class=HTMLResponse)
    def piezas(request: Request):
        n = _pagina(request.query_params.get("pagina"))
        try:
            filas, total = leer(("piezas", n), lambda: op.piezas(n))
            error = None
        except Exception as e:  # noqa: BLE001
            log.warning("El panel no pudo leer las piezas: %s", e)
            filas, total, error = [], 0, "No se han podido leer las piezas."
        return pagina(
            request,
            "piezas.html",
            "piezas",
            filas=filas,
            total=total,
            error=error,
            n=n,
            por_pagina=consultas.POR_PAGINA,
        )

    return r
