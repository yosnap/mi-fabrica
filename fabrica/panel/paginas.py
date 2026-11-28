"""Páginas de lectura que completan la portada: lo pendiente de aprobar y el radar de la semana."""

import logging
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from fabrica.panel import portada
from fabrica.settings import Settings

log = logging.getLogger("fabrica.panel")
MAXIMO = 50
Lector = Callable[[str, Settings, datetime, int], Any]


def crear_router(
    plantillas: Jinja2Templates,
    ajustes: Callable[[], Settings],
) -> APIRouter:
    r = APIRouter()

    def leer(lector: Lector, perfil: str) -> tuple[Any, str | None]:
        a = ajustes()
        ahora = datetime.now(UTC).astimezone(ZoneInfo(a.zona_horaria))
        try:
            return lector(perfil, a, ahora, MAXIMO), None
        except Exception as e:  # noqa: BLE001 - la página dice que no pudo leer, no se rompe
            log.warning("El panel no pudo leer %s de %s: %s", lector.__name__, perfil, e)
            return None, "No se ha podido leer."

    @r.get("/por-aprobar", response_class=HTMLResponse)
    def por_aprobar(request: Request, perfil: str):
        datos, error = leer(portada._pendiente, perfil)
        return plantillas.TemplateResponse(
            request,
            "por_aprobar.html",
            {"pagina": "por_aprobar", "pendiente": datos, "error": error},
        )

    @r.get("/radar", response_class=HTMLResponse)
    def radar_semanal(request: Request, perfil: str):
        datos, error = leer(portada._radar, perfil)
        return plantillas.TemplateResponse(
            request, "radar.html", {"pagina": "radar", "radar": datos, "error": error}
        )

    return r
