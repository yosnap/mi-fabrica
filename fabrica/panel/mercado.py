"""Páginas de ideas de contenido y señales del mercado."""

import logging
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from urllib.parse import parse_qs, parse_qsl, urlencode

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from fabrica.panel import consultas
from fabrica.panel.corridas import _pagina
from fabrica.panel.lectura import Lecturas

log = logging.getLogger("fabrica.panel")

ESTADOS_IDEA = ("propuesta", "guardada", "producida", "descartada")
CON_CONFIRMACION = {"descartar", "retirar"}
AVISOS = {
    "hecho": ("ok", "Hecho."),
    "nohecho": ("error", "No se pudo: ya estaba decidida o no existe."),
    "error": ("error", "No se pudo guardar. Inténtalo de nuevo en un momento."),
}


# A dónde vuelve el usuario tras una acción: solo la lista de ideas de su perfil (con su filtro y página).
CONSULTA_DESTINO = r"(\?[A-Za-z0-9_=&%.\-]{0,200})?"


def _destino(perfil: str, valor: str | None) -> str:
    base = f"/p/{perfil}/ideas"
    return valor if valor and re.fullmatch(re.escape(base) + CONSULTA_DESTINO, valor) else base


def _con_aviso(destino: str, codigo: str) -> str:
    ruta, _, consulta = destino.partition("?")
    parametros = [(k, v) for k, v in parse_qsl(consulta) if k != "aviso"]
    return f"{ruta}?{urlencode([*parametros, ('aviso', codigo)])}"


def _real_decidir(perfil: str, idea_id: int, estado: str) -> bool:
    from fabrica.ideas import repositorio
    from fabrica.perfiles.ficha import en_perfil

    with en_perfil(perfil):
        return repositorio.decidir(idea_id, estado)


def _real_retirar(perfil: str, idea_id: int) -> bool:
    from fabrica.ideas import repositorio
    from fabrica.perfiles.ficha import en_perfil

    with en_perfil(perfil):
        # `retirar` no filtra por perfil: una idea de otro perfil no se toca.
        if repositorio.es_de_otro_perfil(idea_id):
            return False
        return repositorio.retirar(idea_id)


@dataclass
class OperacionesMercado:
    """Lo que el panel lee y puede hacer con ideas y señales; los tests lo sustituyen sin tocar la base."""

    ideas: Callable[[str, str | None, int], tuple[list[dict], int, dict[str, int]]] = (
        consultas.ideas
    )
    idea: Callable[[str, int], dict | None] = consultas.idea
    senales: Callable[[str, str | None, int], tuple[list[dict], int, dict[str, int]]] = (
        consultas.senales
    )
    decidir: Callable[[str, int, str], bool] = _real_decidir
    retirar: Callable[[str, int], bool] = _real_retirar
    lecturas: Lecturas = field(default_factory=Lecturas)


def _filtro(estado: str | None, n: int) -> list[tuple[str, str]]:
    return ([("estado", estado)] if estado else []) + ([("pagina", str(n))] if n > 1 else [])


def crear_router(plantillas: Jinja2Templates, op: OperacionesMercado) -> APIRouter:
    r = APIRouter()

    def pagina(request: Request, nombre: str, activa: str, **contexto):
        return plantillas.TemplateResponse(request, nombre, {"pagina": activa, **contexto})

    def volver(perfil: str, codigo: str, destino: str | None = None) -> RedirectResponse:
        return RedirectResponse(_con_aviso(_destino(perfil, destino), codigo), status_code=303)

    @r.get("/ideas", response_class=HTMLResponse)
    def lista(request: Request, perfil: str):
        estado = request.query_params.get("estado")
        estado = estado if estado in ESTADOS_IDEA else None
        n = _pagina(request.query_params.get("pagina"))
        try:
            filas, total, por_estado = op.lecturas.obtener(
                (perfil, "ideas", estado, n), lambda: op.ideas(perfil, estado, n)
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
            actual=f"/p/{perfil}/ideas"
            + (f"?{urlencode(filtro)}" if (filtro := _filtro(estado, n)) else ""),
        )

    @r.get("/ideas/{idea_id}/confirmar/{accion}", response_class=HTMLResponse)
    def confirmar(request: Request, perfil: str, idea_id: int, accion: str):
        if accion not in CON_CONFIRMACION:
            return HTMLResponse("No existe esa acción.", status_code=404)
        destino = _destino(perfil, request.query_params.get("volver"))
        try:
            idea = op.lecturas.obtener((perfil, "idea", idea_id), lambda: op.idea(perfil, idea_id))
        except Exception as e:  # noqa: BLE001
            log.warning("El panel no pudo leer la idea %s: %s", idea_id, e)
            return volver(perfil, "error", destino)
        # La acción tiene que corresponder al estado actual de la idea.
        esperado = "propuesta" if accion == "descartar" else "guardada"
        if idea is None or idea["estado"] != esperado:
            return volver(perfil, "nohecho", destino)
        return pagina(
            request, "confirmar_idea.html", "ideas", idea=idea, accion=accion, destino=destino
        )

    @r.post("/ideas/{idea_id}/{accion}")
    async def accionar(
        request: Request, perfil: str, idea_id: int, accion: str
    ) -> RedirectResponse:
        datos = parse_qs((await request.body()).decode("utf-8", "replace"))
        destino = (datos.get("volver") or [""])[0]
        try:
            if accion == "guardar":
                hecho = op.decidir(perfil, idea_id, "guardada")
            elif accion == "descartar":
                hecho = op.decidir(perfil, idea_id, "descartada")
            elif accion == "retirar":
                hecho = op.retirar(perfil, idea_id)
            else:
                return volver(perfil, "nohecho", destino)
        except Exception:
            log.exception("No se pudo cambiar la idea %s", idea_id)
            return volver(perfil, "error", destino)
        op.lecturas.invalidar()
        return volver(perfil, "hecho" if hecho else "nohecho", destino)

    @r.get("/senales", response_class=HTMLResponse)
    def senales(request: Request, perfil: str):
        tipo = request.query_params.get("tipo")
        tipo = tipo if tipo in consultas.TIPOS_SENAL else None
        n = _pagina(request.query_params.get("pagina"))
        try:
            filas, total, por_tipo = op.lecturas.obtener(
                (perfil, "senales", tipo, n), lambda: op.senales(perfil, tipo, n)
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
