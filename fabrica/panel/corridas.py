"""Páginas de entregas, publicaciones y piezas vigiladas; y la decisión de aprobar o rechazar una entrega."""

import logging
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates

from fabrica.orquestacion.eventos import (
    DECISIONES,
    TEMA_APROBACION,
    mensaje_aprobacion,
    perfil_de_run_id,
)
from fabrica.panel import consultas, previsualizaciones, veredicto
from fabrica.panel.lectura import Lecturas
from fabrica.panel.perfil import PREFIJO, autor_de, marca_de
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
    "enviada": ("ok", "Decisión enviada. La entrega seguirá su curso en unos segundos."),
    "noespera": ("error", "Esta entrega no está esperando aprobación."),
    "sinflujo": (
        "error",
        (
            "El flujo de esta entrega ya no está activo, así que no puede recibir la decisión. "
            "Se puede archivar con la terminal."
        ),
    ),
    "noadmite": ("error", "Esa entrega no admite esa decisión."),
    "ajena": ("error", "Esa entrega es de otro perfil: no se puede decidir desde aquí."),
    "error": (
        "error",
        "No se pudo enviar o comprobar la decisión. Inténtalo de nuevo en un momento.",
    ),
}
ESTADOS_PUBLICACION = (
    "esperando_aprobacion",
    "aprobada",
    "borrador",
    "enviando",
    "programada",
    "publicada",
    "incierta",
    "fallida",
    "cancelada",
)


def _flujo_activo(run_id: str) -> bool:
    """¿Hay un flujo vivo, de esta versión, esperando la decisión?

    Solo «no existe» cuenta como flujo muerto; cualquier otro fallo (la base, DBOS) se propaga para que
    el panel diga que no pudo comprobarlo, no que el flujo está roto. Un flujo de otra versión sigue
    «PENDING» pero nadie lo va a recuperar, así que tampoco vale.
    """
    from dbos import DBOS
    from dbos._error import DBOSNonExistentWorkflowError

    from fabrica.orquestacion.arranque import VERSION_FLUJO

    try:
        estado = DBOS.retrieve_workflow(run_id).get_status()
    except DBOSNonExistentWorkflowError:
        return False
    return estado.status == "PENDING" and estado.app_version == VERSION_FLUJO


def _enviar(run_id: str, decision: str, perfil: str) -> None:
    """Una sola decisión por corrida: decidir dos veces (doble clic, o a la vez por Telegram) no duplica.

    La decisión va firmada con el autor del perfil (`autor_panel` de su ficha)."""
    from dbos import DBOS

    DBOS.send(
        run_id,
        mensaje_aprobacion(decision, autor_de(perfil), "panel"),
        TEMA_APROBACION,
        idempotency_key=f"panel-{run_id}",
    )


def decisiones_admitidas(run_id: str, datos: dict) -> tuple[str, ...]:
    """Qué decisiones entiende el flujo de esa entrega.

    El flujo del short trata todo lo que no sea «aprobado» como un rechazo, así que ahí «sin vídeo» no
    existe. En la entrega normal solo tiene sentido si hay un reel que dejar fuera.
    """
    if run_id.startswith("short-"):
        return ("aprobado", "rechazado")
    hay_reel = any(a["tipo"] == "reel" for a in datos["archivos"])
    return DECISIONES if hay_reel else ("aprobado", "rechazado")


@dataclass
class OperacionesCorridas:
    """Lo que el panel lee y puede hacer con las entregas; los tests lo sustituyen sin tocar la base."""

    lista: Callable[[str, int], tuple[list[dict], int]] = consultas.corridas
    detalle: Callable[[str, str], dict | None] = consultas.corrida
    estado: Callable[[str, str], str | None] = consultas.estado_de
    archivo: Callable[[str, str, int], tuple[str, str] | None] = consultas.archivo
    publicaciones: Callable[[str, str | None, int], tuple[list[dict], int, dict[str, int]]] = (
        consultas.publicaciones
    )
    piezas: Callable[[str, int], tuple[list[dict], int]] = consultas.piezas
    flujo_activo: Callable[[str], bool] = _flujo_activo
    enviar: Callable[[str, str, str], None] = _enviar
    lecturas: Lecturas = field(default_factory=Lecturas)


def _maquetas(datos: dict, perfil: str) -> list[previsualizaciones.Maqueta]:
    """Maquetas de las publicaciones; si algo falla la ficha se ve igual, con los textos de siempre."""
    try:
        marca = marca_de(perfil)
        return previsualizaciones.maquetas(
            datos, perfil, f"{PREFIJO}/{perfil}", marca["nombre"], marca["logo"]
        )
    except Exception:
        log.exception("El panel no pudo preparar las maquetas de %s", datos.get("id"))
        return []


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

    @r.get("/entregas", response_class=HTMLResponse)
    def lista(request: Request, perfil: str):
        n = _pagina(request.query_params.get("pagina"))
        try:
            filas, total = leer((perfil, "corridas", n), lambda: op.lista(perfil, n))
            error = None
        except Exception as e:  # noqa: BLE001
            log.warning("El panel no pudo leer las entregas: %s", e)
            filas, total, error = [], 0, "No se han podido leer las entregas."
        return pagina(
            request,
            "corridas.html",
            "corridas",
            filas=filas,
            error=error,
            aviso=AVISOS.get(request.query_params.get("aviso", "")),
            n=n,
            total=total,
            por_pagina=consultas.POR_PAGINA,
        )

    @r.get("/entregas/{run_id}", response_class=HTMLResponse)
    def detalle(request: Request, perfil: str, run_id: str):
        if not RUN_ID.match(run_id):
            return HTMLResponse("No existe esa entrega.", status_code=404)
        try:
            datos = leer((perfil, "corrida", run_id), lambda: op.detalle(perfil, run_id))
        except Exception as e:  # noqa: BLE001
            log.warning("El panel no pudo leer la entrega %s: %s", run_id, e)
            return pagina(
                request,
                "corrida.html",
                "corridas",
                c=None,
                error="No se ha podido leer la entrega.",
            )
        if datos is None:
            return HTMLResponse("No existe esa entrega.", status_code=404)
        codigo = request.query_params.get("aviso", "")
        # Tras enviar la decisión se quitan los botones: una segunda decisión no cambiaría nada.
        esperando = datos["estado"] == ESTADO_ESPERA and codigo != "enviada"
        return pagina(
            request,
            "corrida.html",
            "corridas",
            c=datos,
            error=None,
            aviso=AVISOS.get(codigo),
            esperando=esperando,
            decisiones=decisiones_admitidas(run_id, datos) if esperando else (),
            etiquetas=ETIQUETAS_DECISION,
            veredicto=veredicto.resumen(datos),
            maquetas=_maquetas(datos, perfil),
            modo=ajustes().publicacion_modo,
        )

    @r.get("/entregas/{run_id}/archivos/{archivo_id}")
    def descargar(perfil: str, run_id: str, archivo_id: str, descargar: str | None = None):
        if not RUN_ID.match(run_id) or not archivo_id.isdigit():
            return Response("No existe.", status_code=404)
        try:
            fila = op.archivo(perfil, run_id, int(archivo_id))
        except Exception:  # noqa: BLE001
            return Response("No se ha podido leer.", status_code=503)
        ruta = _ruta_segura(ajustes().artefactos_dir, fila[1]) if fila else None
        tipo = TIPOS_ARCHIVO.get(ruta.suffix.lower()) if ruta else None
        if ruta is None or tipo is None:
            return Response("No existe.", status_code=404)
        if tipo == "application/pdf":
            # En la ficha se hojea dentro de la página; con `?descargar=1` se baja con su nombre.
            if descargar == "1":
                return FileResponse(
                    ruta,
                    media_type=tipo,
                    filename=ruta.name,
                    content_disposition_type="attachment",
                )
            return FileResponse(
                ruta,
                media_type=tipo,
                headers={
                    "Content-Disposition": "inline",
                    # El visor del navegador enmarca el propio PDF: puede enmarcarse desde el panel.
                    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'self'; base-uri 'none'; form-action 'none'",
                },
            )
        return FileResponse(ruta, media_type=tipo)

    @r.get("/entregas/{run_id}/decision/{decision}", response_class=HTMLResponse)
    def confirmar(request: Request, perfil: str, run_id: str, decision: str):
        if decision not in DECISIONES or not RUN_ID.match(run_id):
            return HTMLResponse("No existe esa acción.", status_code=404)
        try:
            datos = leer((perfil, "corrida", run_id), lambda: op.detalle(perfil, run_id))
        except Exception as e:  # noqa: BLE001
            log.warning("El panel no pudo leer la entrega %s: %s", run_id, e)
            return RedirectResponse(f"/p/{perfil}/entregas/{run_id}?aviso=error", status_code=303)
        if datos is None or decision not in decisiones_admitidas(run_id, datos):
            return HTMLResponse("Esa entrega no admite esa acción.", status_code=404)
        return pagina(
            request,
            "decision.html",
            "corridas",
            run_id=run_id,
            titulo=datos["angulo"]["titulo"] if datos["angulo"] else None,
            decision=decision,
            etiqueta=ETIQUETAS_DECISION[decision],
            modo=ajustes().publicacion_modo,
            es_short=run_id.startswith("short-"),
        )

    @r.post("/entregas/{run_id}/decision/{decision}")
    def decidir(perfil: str, run_id: str, decision: str) -> Response:
        if decision not in DECISIONES or not RUN_ID.match(run_id):
            return Response("No existe esa acción.", status_code=404)

        def volver(codigo: str) -> RedirectResponse:
            return RedirectResponse(
                f"/p/{perfil}/entregas/{run_id}?aviso={codigo}", status_code=303
            )

        # Una entrega de otro perfil no se decide desde este: ni se consulta ni se envía nada al flujo.
        # Los shorts no llevan el perfil en el nombre; de ellos responde el filtro por perfil de `estado`.
        if not run_id.startswith("short-") and perfil_de_run_id(run_id) != perfil:
            return RedirectResponse(f"/p/{perfil}/entregas?aviso=ajena", status_code=303)
        try:
            if op.estado(perfil, run_id) != ESTADO_ESPERA:
                return volver("noespera")
            datos = leer((perfil, "corrida", run_id), lambda: op.detalle(perfil, run_id))
            if datos is None or decision not in decisiones_admitidas(run_id, datos):
                return volver("noadmite")
            if not op.flujo_activo(run_id):
                return volver("sinflujo")
            op.enviar(run_id, decision, perfil)
        except Exception:
            log.exception("No se pudo enviar la decisión de %s", run_id)
            return volver("error")
        op.lecturas.invalidar()
        return volver("enviada")

    @r.api_route("/corridas", methods=["GET", "HEAD", "POST"], include_in_schema=False)
    @r.api_route("/corridas/{resto:path}", methods=["GET", "HEAD", "POST"], include_in_schema=False)
    def ruta_antigua(request: Request, perfil: str, resto: str = ""):
        """Las rutas de antes de llamarlas «entregas» redirigen a la nueva, con su query string."""
        destino = f"{PREFIJO}/{perfil}/entregas" + (f"/{resto}" if resto else "")
        if request.url.query:
            destino += f"?{request.url.query}"
        metodo = request.method
        return RedirectResponse(destino, status_code=301 if metodo in ("GET", "HEAD") else 308)

    @r.get("/publicaciones", response_class=HTMLResponse)
    def publicaciones(request: Request, perfil: str):
        estado = request.query_params.get("estado")
        estado = estado if estado in ESTADOS_PUBLICACION else None
        n = _pagina(request.query_params.get("pagina"))
        try:
            filas, total, por_estado = leer(
                (perfil, "pub", estado, n), lambda: op.publicaciones(perfil, estado, n)
            )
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
    def piezas(request: Request, perfil: str):
        n = _pagina(request.query_params.get("pagina"))
        try:
            filas, total = leer((perfil, "piezas", n), lambda: op.piezas(perfil, n))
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
