"""Perfil elegido en el panel: va en la ruta (`/p/<perfil>/...`) y solo vale si tiene ficha.

Un nombre inventado o con caracteres raros da 404 antes de llegar a ninguna consulta. La marca del perfil
(nombre, acento, logo) sale de su ficha: el panel no lleva ninguna marca propia.
"""

import logging
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, Response

from fabrica.perfiles import ficha

log = logging.getLogger("fabrica.panel")

PREFIJO = "/p"
OSCURO = "#14120f"
CLARO = "#ffffff"
TIPOS_LOGO = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
}


def perfil_valido(perfil: str, request: Request) -> str:
    """Dependencia de todas las rutas de un perfil: lo valida y lo deja en `request.state`."""
    try:
        ficha.validar_nombre(perfil)
    except ficha.FichaInvalida:
        raise HTTPException(status_code=404, detail="No existe ese perfil.") from None
    if perfil not in ficha.perfiles_con_ficha():
        raise HTTPException(status_code=404, detail="No existe ese perfil.")
    request.state.perfil = perfil
    return perfil


def _ficha_de(perfil: str) -> ficha.Ficha | None:
    try:
        return ficha.cargar(perfil)
    except (ficha.FichaInvalida, OSError, ValueError) as e:
        log.warning("El panel no pudo leer la ficha de %s: %s", perfil, e)
        return None


def _ruta_logo(perfil: str, f: ficha.Ficha | None) -> Path | None:
    if f is None or f.marca is None or not f.marca.logo:
        return None
    carpeta = ficha.carpeta(perfil).resolve()
    ruta = (carpeta / f.marca.logo).resolve()
    return ruta if ruta.parent == carpeta and ruta.is_file() else None


def marca_de(perfil: str) -> dict:
    """Lo que la cabecera enseña del perfil: su nombre y si tiene logo propio."""
    f = _ficha_de(perfil)
    return {"nombre": f.nombre if f else perfil, "logo": _ruta_logo(perfil, f) is not None}


def autor_de(perfil: str) -> str:
    """Quién firma las decisiones tomadas desde el panel: `autor_panel` de la ficha o, si falta, el perfil."""
    f = _ficha_de(perfil)
    return (f.autor_panel if f else "") or perfil


def _luminancia(color: str) -> float:
    def canal(c: int) -> float:
        v = c / 255
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4

    r, g, b = (int(color[i : i + 2], 16) for i in (1, 3, 5))
    return 0.2126 * canal(r) + 0.7152 * canal(g) + 0.0722 * canal(b)


def contraste(a: str, b: str) -> float:
    claro, oscuro = sorted((_luminancia(a), _luminancia(b)), reverse=True)
    return (claro + 0.05) / (oscuro + 0.05)


def texto_sobre(color: str) -> str:
    """Blanco o casi negro, el que mejor se lea sobre ese color de acento (siempre al menos 4,5:1)."""
    return CLARO if contraste(color, CLARO) >= contraste(color, OSCURO) else OSCURO


def hoja_de_marca(perfil: str) -> str:
    """CSS con el acento del perfil; vacío si no tiene (el panel usa entonces su acento neutro)."""
    f = _ficha_de(perfil)
    if f is None or f.marca is None or not f.marca.color:
        return ""
    return f":root {{ --acento: {f.marca.color}; --sobre-acento: {texto_sobre(f.marca.color)}; }}\n"


def contexto_plantilla(request: Request) -> dict:
    """Variables que ven todas las plantillas: el perfil de la ruta, su marca y la lista cerrada de perfiles."""
    perfil = getattr(request.state, "perfil", None)
    if perfil is None:
        return {
            "perfil": None,
            "b": "",
            "marca_perfil": None,
            "perfiles": [],
            "tema": _tema(request),
        }
    return {
        "perfil": perfil,
        "b": f"{PREFIJO}/{perfil}",
        "marca_perfil": marca_de(perfil),
        "perfiles": ficha.perfiles_con_ficha(),
        "tema": _tema(request),
    }


def _tema(request: Request) -> str:
    valor = request.cookies.get("tema", "")
    return valor if valor in ("claro", "oscuro") else ""


def crear_router() -> APIRouter:
    """Marca del perfil: hoja de acento y logo. Cuelgan de `/p/<perfil>`."""
    r = APIRouter()

    @r.get("/marca.css")
    def hoja(perfil: str) -> Response:
        return Response(hoja_de_marca(perfil), media_type="text/css")

    @r.get("/logo")
    def logo(perfil: str) -> Response:
        ruta = _ruta_logo(perfil, _ficha_de(perfil))
        tipo = TIPOS_LOGO.get(ruta.suffix.lower()) if ruta else None
        if ruta is None or tipo is None:
            return Response("No hay logo.", status_code=404)
        return FileResponse(ruta, media_type=tipo)

    return r
