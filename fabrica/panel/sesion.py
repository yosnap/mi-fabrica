"""Páginas de entrada y salida del panel."""

import logging
from urllib.parse import parse_qs

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from starlette.concurrency import run_in_threadpool

from fabrica.panel.acceso import COOKIE, DURACION_SESION_S, Acceso

log = logging.getLogger("fabrica.panel")
MAX_CUERPO = 8192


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
        # Primero se reserva el intento: si hay más gastados de la cuenta, ni se lee el cuerpo ni se calcula nada.
        if not acceso.limitador.reservar():
            return pagina(
                request, "Demasiados intentos. Espera unos minutos y vuelve a probar.", 429
            )
        cuerpo = b""
        async for trozo in request.stream():
            cuerpo += trozo
            if len(cuerpo) > MAX_CUERPO:
                return pagina(request, "La petición es demasiado grande.", 413)
        clave = (parse_qs(cuerpo.decode("utf-8", "replace")).get("clave") or [""])[0]
        # scrypt tarda decenas de milisegundos: en otro hilo, para no bloquear el resto del panel.
        if not await run_in_threadpool(acceso.verificar, clave):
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
