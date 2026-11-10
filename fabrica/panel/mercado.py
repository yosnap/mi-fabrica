"""Páginas de ideas de contenido y señales del mercado."""

import logging
from collections.abc import Callable
from dataclasses import dataclass, field

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from fabrica.panel import consultas
from fabrica.panel.corridas import _pagina
from fabrica.panel.lectura import Lecturas

log = logging.getLogger("fabrica.panel")

ESTADOS_IDEA = ("propuesta", "guardada", "producida", "descartada")
# acción -> (estado que exige la idea, función de repositorio)
CON_CONFIRMACION = {"descartar", "retirar"}
AVISOS = {
    "hecho": ("ok", "Hecho."),
    "nohecho": ("error", "No se pudo: ya estaba decidida o no existe."),
    "error": ("error", "No se pudo guardar. Inténtalo de nuevo en un momento."),
}


def _real_decidir(idea_id: int, estado: str) -> bool:
    from fabrica.ideas import repositorio

    return repositorio.decidir(idea_id, estado)


def _real_retirar(idea_id: int) -> bool:
    from fabrica.ideas import repositorio

    return repositorio.retirar(idea_id)


@dataclass
class OperacionesMercado:
    """Lo que el panel lee y puede hacer con ideas y señales; los tests lo sustituyen sin tocar la base."""

    ideas: Callable[[str | None, int], tuple[list[dict], int, dict[str, int]]] = consultas.ideas
    idea: Callable[[int], dict | None] = consultas.idea
    senales: Callable[[str | None, int], tuple[list[dict], int, dict[str, int]]] = consultas.senales
    decidir: Callable[[int, str], bool] = _real_decidir
    retirar: Callable[[int], bool] = _real_retirar
    lecturas: Lecturas = field(default_factory=Lecturas)


def crear_router(plantillas: Jinja2Templates, op: OperacionesMercado) -> APIRouter:
    r = APIRouter()

    def pagina(request: Request, nombre: str, activa: str, **contexto):
        return plantillas.TemplateResponse(request, nombre, {"pagina": activa, **contexto})

    def volver(codigo: str) -> RedirectResponse:
        return RedirectResponse(f"/ideas?aviso={codigo}", status_code=303)

    @r.get("/ideas", response_class=HTMLResponse)
    def lista(request: Request):
        estado = request.query_params.get("estado")
        estado = estado if estado in ESTADOS_IDEA else None
        n = _pagina(request.query_params.get("pagina"))
        try:
            filas, total, por_estado = op.lecturas.obtener(
                ("ideas", estado, n), lambda: op.ideas(estado, n)
            )
            error = None
        except Exception as e:  # noqa: BLE001
            log.warning("El panel no pudo leer las ideas: %s", e)
            filas, total, por_estado, error = [], 0, {}, "No se han podido leer las ideas."
        return pagina(
            request,
            "ideas.html",
            "ideas",
            filas=filas,
            total=total,
            por_estado=por_estado,
            estado=estado,
            estados=ESTADOS_IDEA,
            error=error,
            n=n,
            por_pagina=consultas.POR_PAGINA,
            aviso=AVISOS.get(request.query_params.get("aviso", "")),
        )

    @r.get("/ideas/{idea_id}/confirmar/{accion}", response_class=HTMLResponse)
    def confirmar(request: Request, idea_id: int, accion: str):
        if accion not in CON_CONFIRMACION:
            return HTMLResponse("No existe esa acción.", status_code=404)
        try:
            idea = op.idea(idea_id)
        except Exception:  # noqa: BLE001
            return volver("error")
        esperado = "propuesta" if accion == "descartar" else "guardada"
        if idea is None or idea["estado"] != esperado:
            return volver("nohecho")
        return pagina(request, "confirmar_idea.html", "ideas", idea=idea, accion=accion)

    @r.post("/ideas/{idea_id}/{accion}")
    def accionar(idea_id: int, accion: str) -> RedirectResponse:
        try:
            if accion == "guardar":
                hecho = op.decidir(idea_id, "guardada")
            elif accion == "descartar":
                hecho = op.decidir(idea_id, "descartada")
            elif accion == "retirar":
                hecho = op.retirar(idea_id)
            else:
                return volver("nohecho")
        except Exception:
            log.exception("No se pudo cambiar la idea %s", idea_id)
            return volver("error")
        op.lecturas.invalidar()
        return volver("hecho" if hecho else "nohecho")

    @r.get("/senales", response_class=HTMLResponse)
    def senales(request: Request):
        tipo = request.query_params.get("tipo")
        tipo = tipo if tipo in consultas.TIPOS_SENAL else None
        n = _pagina(request.query_params.get("pagina"))
        try:
            filas, total, por_tipo = op.lecturas.obtener(
                ("senales", tipo, n), lambda: op.senales(tipo, n)
            )
            error = None
        except Exception as e:  # noqa: BLE001
            log.warning("El panel no pudo leer las señales: %s", e)
            filas, total, por_tipo, error = [], 0, {}, "No se han podido leer las señales."
        return pagina(
            request,
            "senales.html",
            "senales",
            filas=filas,
            total=total,
            por_tipo=por_tipo,
            tipo=tipo,
            tipos=consultas.TIPOS_SENAL,
            error=error,
            n=n,
            por_pagina=consultas.POR_PAGINA,
        )

    return r
