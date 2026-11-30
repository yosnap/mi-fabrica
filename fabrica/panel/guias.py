"""Rutas de «Guías en PDF» en Ajustes: elegir almacén, guardar sus credenciales y probar la conexión.

Los secretos entran por el formulario y se guardan en el perfil; nunca vuelven al navegador. Cuelgan de
`/p/<perfil>/ajustes/guias`."""

import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any
from urllib.parse import parse_qs

from fastapi import APIRouter, Request
from fastapi.responses import RedirectResponse
from starlette.concurrency import run_in_threadpool

from fabrica.guia import configuracion

log = logging.getLogger("fabrica.panel")
MAX_CUERPO = 64 * 1024
DEMASIADO_GRANDE = "El formulario es demasiado grande (máximo 64 KB). No se ha guardado nada."
# Campos del formulario que se vuelven a enseñar si hay un error (nunca los secretos).
CAMPOS_VISIBLES = {
    "bunny_zona": "zona",
    "bunny_url_publica": "url_publica",
    "bunny_region": "region",
    "bunny_carpeta": "carpeta",
    "drive_carpeta_id": "carpeta_id",
    "drive_cuenta_ruta": "cuenta_ruta",
}


@dataclass
class OperacionesGuias:
    """Lo que el panel hace con las guías; los tests lo sustituyen sin tocar el perfil ni la red."""

    guardar: Callable[[str, dict], None] = configuracion.guardar
    probar: Callable[[str], tuple[bool, str]] = configuracion.probar


Mostrar = Callable[..., Awaitable[Any]]


def crear_router(op: OperacionesGuias, mostrar: Mostrar) -> APIRouter:
    r = APIRouter()

    async def formulario(request: Request) -> dict[str, str] | None:
        """Datos del formulario; None si el cuerpo supera el límite (se registra el rechazo, sin contenido)."""
        cuerpo = await request.body()
        if len(cuerpo) > MAX_CUERPO:
            log.warning(
                "Formulario rechazado por tamaño en %s: %d bytes (máximo %d)",
                request.url.path,
                len(cuerpo),
                MAX_CUERPO,
            )
            return None
        datos = parse_qs(cuerpo.decode("utf-8", "replace"), keep_blank_values=True)
        return {k: v[0] for k, v in datos.items() if v}

    @r.post("/ajustes/guias")
    async def guardar(request: Request, perfil: str):
        datos = await formulario(request)
        if datos is None:
            return await mostrar(
                request, perfil, status_code=413, guias={"errores": [DEMASIADO_GRANDE]}
            )
        try:
            await run_in_threadpool(op.guardar, perfil, datos)
        except configuracion.ConfiguracionInvalida as e:
            valores = {dest: datos.get(campo, "") for campo, dest in CAMPOS_VISIBLES.items()}
            return await mostrar(
                request,
                perfil,
                status_code=422,
                guias={
                    "errores": e.errores,
                    "almacen": datos.get("almacen", ""),
                    "bunny": {k: valores[k] for k in ("zona", "url_publica", "region", "carpeta")},
                    "drive": {k: valores[k] for k in ("carpeta_id", "cuenta_ruta")},
                },
            )
        except Exception:
            log.exception("No se pudo guardar el almacén de guías de %s", perfil)
            return RedirectResponse(f"/p/{perfil}/ajustes?aviso=error", status_code=303)
        return RedirectResponse(f"/p/{perfil}/ajustes?aviso=guias", status_code=303)

    @r.post("/ajustes/guias/probar")
    async def probar(request: Request, perfil: str):
        try:
            ok, mensaje = await run_in_threadpool(op.probar, perfil)
        except Exception:
            log.exception("Fallo inesperado al probar el almacén de guías de %s", perfil)
            ok, mensaje = False, "La prueba ha fallado de forma inesperada."
        return await mostrar(request, perfil, guias={"prueba": {"ok": ok, "mensaje": mensaje}})

    return r
