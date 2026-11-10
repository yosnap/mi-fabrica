"""Aplicación web del panel. Solo responde a peticiones dirigidas a localhost."""

import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, PlainTextResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from fabrica import marca
from fabrica.panel import ajustes as panel_ajustes
from fabrica.panel import corridas, mercado, sesion
from fabrica.panel.acceso import Acceso
from fabrica.panel.competidores import Operaciones, crear_router
from fabrica.panel.datos import resumen_estado
from fabrica.settings import Settings, cargar

AQUI = Path(__file__).parent
HOSTS_PERMITIDOS = {"127.0.0.1", "localhost", "[::1]"}
CABECERAS = {
    "Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
    "X-Content-Type-Options": "nosniff",
    # «same-origin» y no «no-referrer»: con esta última el navegador manda `Origin: null` en los formularios
    # y el filtro de origen los rechazaría. Hacia otras webs sigue sin enviarse nada.
    "Referrer-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Cache-Control": "no-store",
}


_ANFITRION = re.compile(r"^(\[[0-9a-fA-F:]+\]|[A-Za-z0-9.-]+)(:\d{1,5})?$")
METODOS_SEGUROS = {"GET", "HEAD", "OPTIONS"}


def _anfitrion(cabecera: str) -> str:
    """Nombre del anfitrión sin el puerto (admite `[::1]:8742`); vacío si la cabecera no es válida."""
    m = _ANFITRION.match(cabecera)
    return m.group(1) if m else ""


def _origen_permitido(request: Request) -> bool:
    """Las acciones que cambian datos solo valen si las lanza una página del propio panel.

    El panel no tiene login: sin esta comprobación, cualquier web abierta en el navegador podría
    enviarle un formulario a 127.0.0.1.
    """
    if request.method in METODOS_SEGUROS:
        return True
    if request.headers.get("sec-fetch-site", "same-origin") not in {"same-origin", "none"}:
        return False
    origen = request.headers.get("origin")
    if origen is None:
        return True
    return origen.split("://", 1)[-1] == request.headers.get("host")


def _publica(ruta: str) -> bool:
    """Lo único que se ve sin haber entrado: la página de entrada, sus estilos y la comprobación de vida."""
    return ruta in ("/entrar", "/salud") or ruta.startswith("/estaticos/")


def crear_app(
    ajustes: Callable[[], Settings] = cargar,
    estado: Callable[[Settings], dict[str, Any]] = resumen_estado,
    competidores: Operaciones | None = None,
    operaciones_corridas: corridas.OperacionesCorridas | None = None,
    operaciones_mercado: mercado.OperacionesMercado | None = None,
    operaciones_ajustes: panel_ajustes.OperacionesAjustes | None = None,
    acceso: Acceso | None = None,
) -> FastAPI:
    acceso = acceso or Acceso()
    app = FastAPI(title="Panel de la fábrica", docs_url=None, redoc_url=None, openapi_url=None)
    plantillas = Jinja2Templates(directory=AQUI / "plantillas")
    app.mount("/estaticos", StaticFiles(directory=AQUI / "estaticos"), name="estaticos")

    @app.middleware("http")
    async def solo_local(request: Request, siguiente):
        # Evita que una web cualquiera lea el panel a través del navegador (DNS rebinding).
        if _anfitrion(request.headers.get("host", "")) not in HOSTS_PERMITIDOS:
            respuesta = PlainTextResponse("Solo desde este ordenador.", status_code=403)
        elif not _origen_permitido(request):
            respuesta = PlainTextResponse("Petición de otro origen rechazada.", status_code=403)
        else:
            request.state.exigido = acceso.exigido
            request.state.sesion = acceso.entra(request.cookies)
            if not request.state.sesion and not _publica(request.url.path):
                respuesta = RedirectResponse("/entrar", status_code=303)
            else:
                respuesta = await siguiente(request)
        for nombre, valor in CABECERAS.items():
            respuesta.headers[nombre] = valor
        return respuesta

    app.include_router(sesion.crear_router(plantillas, acceso))
    app.include_router(
        panel_ajustes.crear_router(
            plantillas, operaciones_ajustes or panel_ajustes.OperacionesAjustes()
        )
    )
    app.include_router(crear_router(plantillas, ajustes, competidores or Operaciones()))
    app.include_router(
        corridas.crear_router(
            plantillas, ajustes, operaciones_corridas or corridas.OperacionesCorridas()
        )
    )

    app.include_router(
        mercado.crear_router(plantillas, operaciones_mercado or mercado.OperacionesMercado())
    )

    @app.get("/", response_class=HTMLResponse)
    def inicio(request: Request):
        return plantillas.TemplateResponse(
            request, "inicio.html", {"datos": estado(ajustes()), "marca": marca, "pagina": "inicio"}
        )

    @app.get("/salud", response_class=PlainTextResponse)
    def salud() -> str:
        return "ok"

    return app
