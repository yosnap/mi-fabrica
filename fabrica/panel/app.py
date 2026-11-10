"""Aplicación web del panel. Solo responde a peticiones dirigidas a localhost."""

from collections.abc import Callable
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from fabrica import marca
from fabrica.panel.datos import resumen_estado
from fabrica.settings import Settings, cargar

AQUI = Path(__file__).parent
HOSTS_PERMITIDOS = {"127.0.0.1", "localhost", "[::1]"}
CABECERAS = {
    "Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
}


def _anfitrion(cabecera: str) -> str:
    """Nombre del anfitrión sin el puerto; admite la forma `[::1]:8742`."""
    if cabecera.startswith("["):
        return cabecera.split("]")[0] + "]"
    return cabecera.rsplit(":", 1)[0] if ":" in cabecera else cabecera


def crear_app(
    ajustes: Callable[[], Settings] = cargar,
    estado: Callable[[Settings], dict[str, Any]] = resumen_estado,
) -> FastAPI:
    app = FastAPI(title="Panel de la fábrica", docs_url=None, redoc_url=None, openapi_url=None)
    plantillas = Jinja2Templates(directory=AQUI / "plantillas")
    app.mount("/estaticos", StaticFiles(directory=AQUI / "estaticos"), name="estaticos")

    @app.middleware("http")
    async def solo_local(request: Request, siguiente):
        # Evita que una web cualquiera lea el panel a través del navegador (DNS rebinding).
        if _anfitrion(request.headers.get("host", "")) not in HOSTS_PERMITIDOS:
            return PlainTextResponse("Solo desde este ordenador.", status_code=403)
        respuesta = await siguiente(request)
        for nombre, valor in CABECERAS.items():
            respuesta.headers[nombre] = valor
        return respuesta

    @app.get("/", response_class=HTMLResponse)
    def inicio(request: Request):
        return plantillas.TemplateResponse(
            request, "inicio.html", {"datos": estado(ajustes()), "marca": marca, "pagina": "inicio"}
        )

    @app.get("/salud", response_class=PlainTextResponse)
    def salud() -> str:
        return "ok"

    return app
