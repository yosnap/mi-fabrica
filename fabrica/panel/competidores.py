"""Páginas de competidores: ver por estado y aprobar, descartar, dejar de vigilar, añadir y revisar."""

import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from urllib.parse import parse_qs

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from fabrica.panel import consultas
from fabrica.panel.lectura import Lecturas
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


def _real_decidir(perfil: str, competidor_id: int, estado: str) -> bool:
    from fabrica.perfiles.ficha import en_perfil
    from fabrica.vigilancia import repositorio

    with en_perfil(perfil):
        return repositorio.decidir(competidor_id, estado)


def _real_dejar(perfil: str, competidor_id: int) -> bool:
    from fabrica.perfiles.ficha import en_perfil
    from fabrica.vigilancia import repositorio

    with en_perfil(perfil):
        # `dejar` no filtra por perfil: un competidor de otro perfil no se toca.
        if repositorio.es_de_otro_perfil(competidor_id):
            return False
        return repositorio.dejar(competidor_id)


def _real_anadir(perfil: str, plataforma: str, usuario: str) -> str:
    from fabrica.perfiles.ficha import en_perfil
    from fabrica.vigilancia.servicio import anadir_cuenta

    with en_perfil(perfil):
        return anadir_cuenta(plataforma, usuario)


def _real_revisar(perfil: str, a: Settings) -> str:
    from fabrica.perfiles.ficha import en_perfil
    from fabrica.vigilancia.servicio import revisar_competidores

    # Se ejecuta en el hilo de la tarea: el perfil se fija aquí, no en quien la lanza.
    with en_perfil(perfil):
        return revisar_competidores(a)


def _real_flojas(filas: list[dict]) -> dict[str, str]:
    from fabrica.vigilancia.servicio import cuentas_flojas

    brutas = [
        (f["id"], f["plataforma"], f["nombre"], f["piezas"], f["media"], f["ultima"])
        for f in filas
        if f["estado"] == "aprobado"
    ]
    return dict(cuentas_flojas(brutas, datetime.now(UTC)))


@dataclass
class Operaciones:
    """Lo que el panel puede hacer con los competidores; los tests lo sustituyen sin tocar la base."""

    detalle: Callable[[str], list[dict]] = consultas.competidores
    decidir: Callable[[str, int, str], bool] = _real_decidir
    dejar: Callable[[str, int], bool] = _real_dejar
    anadir: Callable[[str, str, str], str] = _real_anadir
    revisar: Callable[[str, Settings], str] = _real_revisar
    flojas: Callable[[list[dict]], dict[str, str]] = _real_flojas
    tareas: dict[str, Tareas] = field(default_factory=dict)
    lecturas: Lecturas = field(default_factory=Lecturas)

    def tareas_de(self, perfil: str) -> Tareas:
        """Cada perfil tiene sus tareas: la revisión de uno no bloquea ni enseña su resultado a otro."""
        return self.tareas.setdefault(perfil, Tareas())


def _aviso(codigo: str | None) -> tuple[str, str] | None:
    return AVISOS.get(codigo or "")


def _volver(perfil: str, codigo: str) -> RedirectResponse:
    return RedirectResponse(f"/p/{perfil}/competidores?aviso={codigo}", status_code=303)


def crear_router(
    plantillas: Jinja2Templates, ajustes: Callable[[], Settings], op: Operaciones
) -> APIRouter:
    r = APIRouter()

    @r.get("/competidores", response_class=HTMLResponse)
    def lista(request: Request, perfil: str, aviso: str | None = None):
        try:
            filas = op.lecturas.obtener((perfil, "competidores"), lambda: op.detalle(perfil))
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
                "en_curso": op.tareas_de(perfil).en_curso,
                "ultimo": op.tareas_de(perfil).ultimo,
                "plataformas": PLATAFORMAS,
            },
        )

    @r.get("/competidores/{competidor_id}/confirmar/{accion}", response_class=HTMLResponse)
    def confirmar(request: Request, perfil: str, competidor_id: int, accion: str):
        if accion not in CON_CONFIRMACION:
            return HTMLResponse("No existe esa acción.", status_code=404)
        try:
            competidor = next(
                (
                    f
                    for f in op.lecturas.obtener(
                        (perfil, "competidores"), lambda: op.detalle(perfil)
                    )
                    if f["id"] == competidor_id
                ),
                None,
            )
        except Exception:  # noqa: BLE001
            competidor = None
        if competidor is None:
            return _volver(perfil, "nohecho")
        return plantillas.TemplateResponse(
            request,
            "confirmar.html",
            {"pagina": "competidores", "c": competidor, "accion": accion},
        )

    @r.post("/competidores/revisar")
    def revisar(perfil: str) -> RedirectResponse:
        a = ajustes()
        lanzada = op.tareas_de(perfil).lanzar(
            "revisión de competidores", lambda: op.revisar(perfil, a)
        )
        return _volver(perfil, "revision" if lanzada else "ocupado")

    @r.post("/competidores/anadir")
    async def anadir(request: Request, perfil: str) -> RedirectResponse:
        datos = parse_qs((await request.body()).decode("utf-8", "replace"))
        plataforma = (datos.get("plataforma") or [""])[0]
        usuario = (datos.get("usuario") or [""])[0]
        if plataforma not in PLATAFORMAS or not usuario.strip():
            return _volver(perfil, "invalido")
        from fabrica.vigilancia.modelos import ErrorFuente
        from fabrica.vigilancia.servicio import CuentaYaExiste

        try:
            op.anadir(perfil, plataforma, usuario)
        except CuentaYaExiste:
            return _volver(perfil, "yaexiste")
        except ErrorFuente:
            return _volver(perfil, "invalido")
        except Exception:
            log.exception("No se pudo añadir la cuenta")
            return _volver(perfil, "error")
        op.lecturas.invalidar()
        return _volver(perfil, "anadido")

    @r.post("/competidores/{competidor_id}/{accion}")
    def accionar(perfil: str, competidor_id: int, accion: str) -> RedirectResponse:
        if accion not in ACCIONES:
            return _volver(perfil, "nohecho")
        try:
            if accion == "dejar":
                hecho = op.dejar(perfil, competidor_id)
            else:
                hecho = op.decidir(perfil, competidor_id, ACCIONES[accion])  # type: ignore[arg-type]
        except Exception:
            log.exception("No se pudo cambiar el competidor %s", competidor_id)
            hecho = False
        op.lecturas.invalidar()
        return _volver(perfil, "hecho" if hecho else "nohecho")

    return r
