"""Páginas de competidores: ver por estado y aprobar, descartar, dejar de vigilar, añadir y revisar."""

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from urllib.parse import parse_qs

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from fabrica.panel.tareas import Tareas
from fabrica.settings import Settings

log = logging.getLogger("fabrica.panel")

ACCIONES = {"aprobar": "aprobado", "descartar": "descartado", "dejar": None}
CON_CONFIRMACION = {"descartar", "dejar"}
AVISOS = {
    "hecho": ("ok", "Hecho."),
    "nohecho": ("error", "No se pudo: ya estaba decidido o no existe."),
    "anadido": ("ok", "Cuenta añadida y aprobada."),
    "invalido": ("error", "Ese usuario no es válido."),
    "yaexiste": ("error", "Esa cuenta ya estaba en la lista (puede estar descartada)."),
    "error": ("error", "No se pudo guardar. Inténtalo de nuevo en un momento."),
    "revision": ("ok", "Revisión lanzada. Puede tardar unos minutos."),
    "ocupado": ("error", "Ya hay una tarea en marcha."),
}
PLATAFORMAS = {"x": "X", "instagram": "Instagram"}


def _real_detalle() -> list[dict]:
    from fabrica.vigilancia import repositorio

    return repositorio.detalle()


def _real_decidir(competidor_id: int, estado: str) -> bool:
    from fabrica.vigilancia import repositorio

    return repositorio.decidir(competidor_id, estado)


def _real_dejar(competidor_id: int) -> bool:
    from fabrica.vigilancia import repositorio

    return repositorio.dejar(competidor_id)


def _real_anadir(plataforma: str, usuario: str) -> str:
    from fabrica.vigilancia.servicio import anadir_cuenta

    return anadir_cuenta(plataforma, usuario)


def _real_revisar(a: Settings) -> str:
    from fabrica.vigilancia.servicio import revisar_competidores

    return revisar_competidores(a)


def _real_flojas(filas: list[dict]) -> dict[str, str]:
    from fabrica.vigilancia.servicio import cuentas_flojas

    brutas = [
        (f["id"], f["plataforma"], f["nombre"], f["piezas"], f["media"], f["ultima"])
        for f in filas
        if f["estado"] == "aprobado"
    ]
    return dict(cuentas_flojas(brutas, datetime.now(UTC)))


VIDA_LECTURA = 5.0
VIDA_FALLO = 30.0


class Lectura:
    """Guarda unos segundos la lista de competidores y, si la base falla, el fallo.

    Así una base lenta no cuelga cada página durante casi un minuto y cargar la lista no abre una
    conexión por cada clic. Cualquier cambio la invalida.
    """

    def __init__(self, leer: Callable[[], list[dict]]) -> None:
        self._leer = leer
        self._valor: list[dict] | None = None
        self._error: Exception | None = None
        self._hasta = 0.0

    def obtener(self) -> list[dict]:
        ahora = time.monotonic()
        if ahora >= self._hasta:
            try:
                self._valor, self._error = self._leer(), None
                self._hasta = ahora + VIDA_LECTURA
            except Exception as e:  # noqa: BLE001
                self._valor, self._error = None, e
                self._hasta = ahora + VIDA_FALLO
        if self._error is not None:
            raise self._error
        return self._valor or []

    def invalidar(self) -> None:
        self._hasta = 0.0


@dataclass
class Operaciones:
    """Lo que el panel puede hacer con los competidores; los tests lo sustituyen sin tocar la base."""

    detalle: Callable[[], list[dict]] = _real_detalle
    decidir: Callable[[int, str], bool] = _real_decidir
    dejar: Callable[[int], bool] = _real_dejar
    anadir: Callable[[str, str], str] = _real_anadir
    revisar: Callable[[Settings], str] = _real_revisar
    flojas: Callable[[list[dict]], dict[str, str]] = _real_flojas
    tareas: Tareas = field(default_factory=Tareas)


def _aviso(codigo: str | None) -> tuple[str, str] | None:
    return AVISOS.get(codigo or "")


def _volver(codigo: str) -> RedirectResponse:
    return RedirectResponse(f"/competidores?aviso={codigo}", status_code=303)


def crear_router(
    plantillas: Jinja2Templates, ajustes: Callable[[], Settings], op: Operaciones
) -> APIRouter:
    r = APIRouter()
    lectura = Lectura(op.detalle)

    @r.get("/competidores", response_class=HTMLResponse)
    def lista(request: Request, aviso: str | None = None):
        try:
            filas = lectura.obtener()
            flojas = op.flojas(filas)
            error = None
        except Exception as e:  # noqa: BLE001 - sin base la página avisa en vez de dar un 500
            log.warning("El panel no pudo leer los competidores: %s", e)
            filas, flojas, error = [], {}, "No se han podido leer los competidores."
        grupos = {
            e: [f for f in filas if f["estado"] == e]
            for e in ("propuesto", "aprobado", "descartado")
        }
        return plantillas.TemplateResponse(
            request,
            "competidores.html",
            {
                "pagina": "competidores",
                "grupos": grupos,
                "flojas": flojas,
                "error": error,
                "aviso": _aviso(aviso),
                "en_curso": op.tareas.en_curso,
                "ultimo": op.tareas.ultimo,
                "plataformas": PLATAFORMAS,
            },
        )

    @r.get("/competidores/{competidor_id}/confirmar/{accion}", response_class=HTMLResponse)
    def confirmar(request: Request, competidor_id: int, accion: str):
        if accion not in CON_CONFIRMACION:
            return HTMLResponse("No existe esa acción.", status_code=404)
        try:
            competidor = next((f for f in lectura.obtener() if f["id"] == competidor_id), None)
        except Exception:  # noqa: BLE001
            competidor = None
        if competidor is None:
            return _volver("nohecho")
        return plantillas.TemplateResponse(
            request,
            "confirmar.html",
            {"pagina": "competidores", "c": competidor, "accion": accion},
        )

    @r.post("/competidores/revisar")
    def revisar() -> RedirectResponse:
        a = ajustes()
        lanzada = op.tareas.lanzar("revisión de competidores", lambda: op.revisar(a))
        return _volver("revision" if lanzada else "ocupado")

    @r.post("/competidores/anadir")
    async def anadir(request: Request) -> RedirectResponse:
        datos = parse_qs((await request.body()).decode("utf-8", "replace"))
        plataforma = (datos.get("plataforma") or [""])[0]
        usuario = (datos.get("usuario") or [""])[0]
        if plataforma not in PLATAFORMAS or not usuario.strip():
            return _volver("invalido")
        from fabrica.vigilancia.modelos import ErrorFuente
        from fabrica.vigilancia.servicio import CuentaYaExiste

        try:
            op.anadir(plataforma, usuario)
        except CuentaYaExiste:
            return _volver("yaexiste")
        except ErrorFuente:
            return _volver("invalido")
        except Exception:
            log.exception("No se pudo añadir la cuenta")
            return _volver("error")
        lectura.invalidar()
        return _volver("anadido")

    @r.post("/competidores/{competidor_id}/{accion}")
    def accionar(competidor_id: int, accion: str) -> RedirectResponse:
        if accion not in ACCIONES:
            return _volver("nohecho")
        try:
            if accion == "dejar":
                hecho = op.dejar(competidor_id)
            else:
                hecho = op.decidir(competidor_id, ACCIONES[accion])  # type: ignore[arg-type]
        except Exception:
            log.exception("No se pudo cambiar el competidor %s", competidor_id)
            hecho = False
        lectura.invalidar()
        return _volver("hecho" if hecho else "nohecho")

    return r
