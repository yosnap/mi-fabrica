"""Páginas de entrada y salida del panel."""

import logging
from urllib.parse import parse_qs

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from fabrica.panel.acceso import COOKIE, DURACION_SESION_S, Acceso

log = logging.getLogger("fabrica.panel")


def crear_router(plantillas: Jinja2Templates, acceso: Acceso) -> APIRouter:
    r = APIRouter()

    def pagina(request: Request, mensaje: str | None = None, estado: int = 200):
        return plantillas.TemplateResponse(
            request,
            "entrar.html",
            {"pagina": "entrar", "mensaje": mensaje, "hay_clave": acceso.hay_clave()},
            status_code=estado,
        )

    @r.get("/entrar", response_class=HTMLResponse)
    def formulario(request: Request):
        if acceso.entra(request.cookies):
            return RedirectResponse("/", status_code=303)
        return pagina(request)

    @r.post("/entrar")
    async def entrar(request: Request):
        if acceso.limitador.bloqueado():
            return pagina(
                request, "Demasiados intentos. Espera unos minutos y vuelve a probar.", 429
            )
        datos = parse_qs((await request.body())[:2048].decode("utf-8", "replace"))
        clave = (datos.get("clave") or [""])[0]
        if not acceso.verificar(clave):
            acceso.limitador.fallo()
            log.warning("Intento de entrada al panel con contraseña incorrecta")
            return pagina(request, "Contraseña incorrecta.", 401)
        acceso.limitador.acierto()
        respuesta = RedirectResponse("/", status_code=303)
        respuesta.set_cookie(
            COOKIE,
            acceso.emitir_sesion(),
            max_age=DURACION_SESION_S,
            httponly=True,
            samesite="strict",
            path="/",
        )
        return respuesta

    @r.post("/salir")
    def salir() -> RedirectResponse:
        respuesta = RedirectResponse("/entrar", status_code=303)
        respuesta.delete_cookie(COOKIE, path="/")
        return respuesta

    return r
