"""Rutas de «Servicio de publicación» en Ajustes: elegir SocialBu o Linkpost, guardar la clave y probarla.

La clave entra por el formulario y se guarda en el perfil; nunca vuelve al navegador. Cuelgan de
`/p/<perfil>/ajustes/publicacion`."""

import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any
from urllib.parse import parse_qs

from fastapi import APIRouter, Request
from fastapi.responses import RedirectResponse
from starlette.concurrency import run_in_threadpool

from fabrica.publicacion import configuracion

log = logging.getLogger("fabrica.panel")
MAX_CUERPO = 16 * 1024


@dataclass
class OperacionesPublicacion:
    """Lo que el panel hace con el servicio de publicación; los tests lo sustituyen sin tocar el perfil ni la red."""

    guardar: Callable[[str, dict], None] = configuracion.guardar
    probar: Callable[[str], tuple[bool, str]] = configuracion.probar


Mostrar = Callable[..., Awaitable[Any]]


def crear_router(op: OperacionesPublicacion, mostrar: Mostrar) -> APIRouter:
    r = APIRouter()

    async def formulario(request: Request) -> dict[str, str]:
        cuerpo = await request.body()
        if len(cuerpo) > MAX_CUERPO:
            return {}
        datos = parse_qs(cuerpo.decode("utf-8", "replace"), keep_blank_values=True)
        return {k: v[0] for k, v in datos.items() if v}

    @r.post("/ajustes/publicacion")
    async def guardar(request: Request, perfil: str):
        datos = await formulario(request)
        try:
            await run_in_threadpool(op.guardar, perfil, datos)
        except configuracion.ConfiguracionInvalida as e:
            return await mostrar(
                request,
                perfil,
                status_code=422,
                publicacion={"errores": e.errores, "servicio": datos.get("servicio", "")},
            )
        except Exception:
            log.exception("No se pudo guardar el servicio de publicación de %s", perfil)
            return RedirectResponse(f"/p/{perfil}/ajustes?aviso=error", status_code=303)
        return RedirectResponse(f"/p/{perfil}/ajustes?aviso=publicacion", status_code=303)

    @r.post("/ajustes/publicacion/probar")
    async def probar(request: Request, perfil: str):
        try:
            ok, mensaje = await run_in_threadpool(op.probar, perfil)
        except Exception:
            log.exception("Fallo inesperado al probar Linkpost de %s", perfil)
            ok, mensaje = False, "La prueba ha fallado de forma inesperada."
        return await mostrar(
            request, perfil, publicacion={"prueba": {"ok": ok, "mensaje": mensaje}}
        )

    return r
