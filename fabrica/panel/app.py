"""Aplicación web del panel. Solo responde a peticiones dirigidas a localhost."""

import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, PlainTextResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.exceptions import HTTPException as ErrorHttp

from fabrica.panel import ajustes as panel_ajustes
from fabrica.panel import corridas, formato, mercado, paginas, sesion
from fabrica.panel.acceso import Acceso
from fabrica.panel.competidores import Operaciones, crear_router
from fabrica.panel.datos import resumen_estado
from fabrica.panel.perfil import PREFIJO, contexto_plantilla, perfil_valido
from fabrica.panel.perfil import crear_router as router_marca
from fabrica.panel.portada import Portada
from fabrica.perfiles import ficha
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


TEMAS = ("claro", "oscuro", "auto")


def _volver_seguro(valor: str | None) -> str:
    """Solo se vuelve a una ruta del propio panel: empieza por «/» y no por «//» ni lleva «\\»."""
    if valor and valor.startswith("/") and not valor.startswith("//") and "\\" not in valor:
        return valor
    return "/"


def crear_app(
    ajustes: Callable[[], Settings] = cargar,
    estado: Callable[[Settings, str], dict[str, Any]] = resumen_estado,
    competidores: Operaciones | None = None,
    operaciones_corridas: corridas.OperacionesCorridas | None = None,
    operaciones_mercado: mercado.OperacionesMercado | None = None,
    operaciones_ajustes: panel_ajustes.OperacionesAjustes | None = None,
    acceso: Acceso | None = None,
    portada: Portada | None = None,
) -> FastAPI:
    acceso = acceso or Acceso()
    portada = portada or Portada()
    app = FastAPI(title="Panel de la fábrica", docs_url=None, redoc_url=None, openapi_url=None)
    plantillas = Jinja2Templates(
        directory=AQUI / "plantillas", context_processors=[contexto_plantilla]
    )
    plantillas.env.filters.update(
        usd=formato.usd,
        estado=formato.estado,
        icono=formato.icono,
        tipo=formato.tipo,
        numero=formato.numero,
        fecha=formato.fecha,
        fecha_corta=formato.fecha_corta,
        nota=formato.nota,
        tamano=formato.tamano,
    )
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
        # Una respuesta puede fijar su propia política (el PDF en línea necesita enmarcarse a sí mismo).
        for nombre, valor in CABECERAS.items():
            respuesta.headers.setdefault(nombre, valor)
        return respuesta

    @app.exception_handler(ErrorHttp)
    async def error_http(request: Request, e: ErrorHttp):
        if e.status_code == 404 and "text/html" in request.headers.get("accept", ""):
            return plantillas.TemplateResponse(
                request, "no_encontrado.html", {"pagina": "", "detalle": e.detail}, status_code=404
            )
        return PlainTextResponse(str(e.detail), status_code=e.status_code)

    app.include_router(sesion.crear_router(plantillas, acceso))

    del_perfil = APIRouter()
    del_perfil.include_router(router_marca())
    del_perfil.include_router(
        panel_ajustes.crear_router(
            plantillas, operaciones_ajustes or panel_ajustes.OperacionesAjustes()
        )
    )
    del_perfil.include_router(crear_router(plantillas, ajustes, competidores or Operaciones()))
    del_perfil.include_router(
        corridas.crear_router(
            plantillas, ajustes, operaciones_corridas or corridas.OperacionesCorridas()
        )
    )
    del_perfil.include_router(
        mercado.crear_router(plantillas, operaciones_mercado or mercado.OperacionesMercado())
    )

    del_perfil.include_router(paginas.crear_router(plantillas, ajustes))

    @del_perfil.get("/", response_class=HTMLResponse)
    def inicio(request: Request, perfil: str):
        return plantillas.TemplateResponse(
            request,
            "inicio.html",
            {
                "datos": estado(a := ajustes(), perfil),
                "portada": portada.resumen(perfil, a),
                "pagina": "inicio",
            },
        )

    app.include_router(
        del_perfil, prefix=f"{PREFIJO}/{{perfil}}", dependencies=[Depends(perfil_valido)]
    )

    @app.get("/", response_class=HTMLResponse)
    def selector(request: Request):
        return plantillas.TemplateResponse(
            request, "selector.html", {"pagina": "", "perfiles_ficha": ficha.perfiles_con_ficha()}
        )

    @app.get("/perfil")
    def cambiar_perfil(perfil: str = ""):
        if perfil not in ficha.perfiles_con_ficha():
            raise HTTPException(status_code=404, detail="No existe ese perfil.")
        return RedirectResponse(f"{PREFIJO}/{perfil}/", status_code=303)

    @app.get("/tema")
    def tema(valor: str = "auto", volver: str | None = None):
        respuesta = RedirectResponse(_volver_seguro(volver), status_code=303)
        if valor in ("claro", "oscuro"):
            respuesta.set_cookie("tema", valor, max_age=365 * 86400, samesite="lax", path="/")
        else:
            respuesta.delete_cookie("tema", path="/")
        return respuesta

    @app.get("/salud", response_class=PlainTextResponse)
    def salud() -> str:
        return "ok"

    return app
