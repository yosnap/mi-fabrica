"""Interruptores y ajustes del panel: se guardan en un fichero aparte del de las claves y se aplican al momento."""

import json
import logging
import os
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from starlette.concurrency import run_in_threadpool

from fabrica import settings
from fabrica.guia import configuracion as guias_config
from fabrica.panel import guias, servicio_publicacion
from fabrica.publicacion import configuracion as publicacion_config
from fabrica.settings import (
    INTERRUPTORES,
    Settings,
    base_viva,
    cargar,
    proveedor_activo,
    proveedor_listo,
)

log = logging.getLogger("fabrica.panel")
_CERROJO = threading.Lock()
MAX_HISTORIAL = 20

# Lo que se enseña de cada interruptor y qué ocurre al cambiarlo.
META = {
    "corrida_nocturna_activa": {
        "etiqueta": "Entrega nocturna",
        "descripcion": "La fábrica investiga, escribe y produce un paquete cada noche y te lo manda a Telegram para aprobar.",
        "al_activar": "Cada noche, a la hora programada, se producirá un paquete y se te enviará para aprobar. Gasta créditos de los modelos.",
        "al_desactivar": "Se quita la programación de cada noche. Lo que ya esté en marcha sigue su curso y puedes lanzar una a mano con `fabrica correr`.",
    },
    "shorts_automaticos": {
        "etiqueta": "Shorts automáticos",
        "descripcion": "Los shorts de tus vídeos largos se preparan solos y te piden aprobación.",
        "al_activar": "Cada vídeo largo que edites generará shorts y te los enviará para aprobar.",
        "al_desactivar": "Los shorts dejan de generarse solos.",
    },
    "producir_aunque_no_pase": {
        "etiqueta": "Producir aunque el guion no pase el control",
        "descripcion": "Si está activo, un guion que no supera el control de calidad se produce igualmente y se te pregunta.",
        "al_activar": "Un guion que no supere el control de calidad se producirá igualmente, con el aviso de lo pendiente.",
        "al_desactivar": "Un guion que no supere el control de calidad parará la entrega.",
    },
    "publicacion_modo": {
        "etiqueta": "Modo de publicación",
        "descripcion": "«borrador» crea los posts como borradores en SocialBu y los lanzas tú; «programar» los deja en cola a su hora.",
        "al_programar": "Al aprobar una entrega, los posts quedarán PROGRAMADOS en SocialBu a la hora indicada y saldrán solos. Ya no serán borradores que lanzas tú.",
        "al_borrador": "Al aprobar una entrega, los posts se crearán como borradores en SocialBu y los lanzarás tú.",
    },
}
VALORES_FORMULARIO = {"on": True, "off": False, "borrador": "borrador", "programar": "programar"}


def _leer_fichero() -> dict:
    try:
        datos = json.loads(settings.FICHERO_AJUSTES.read_text(encoding="utf-8"))
        return datos if isinstance(datos, dict) else {}
    except (OSError, ValueError):
        return {}


def historial() -> list[dict]:
    h = _leer_fichero().get("historial", [])
    return [x for x in h if isinstance(x, dict)][-MAX_HISTORIAL:][::-1]


def guardar(clave: str, valor: Any, por: str = "panel") -> tuple[Any, Any]:
    """Guarda un interruptor con escritura atómica y permisos 0600. Devuelve (valor anterior, valor nuevo)."""
    permitidos = INTERRUPTORES.get(clave)
    if permitidos is None or not any(valor == v and type(valor) is type(v) for v in permitidos):
        raise ValueError("Ajuste o valor no permitido")
    with _CERROJO:
        anterior = getattr(cargar(), clave)
        datos = _leer_fichero()
        valores = datos.get("valores") if isinstance(datos.get("valores"), dict) else {}
        valores[clave] = valor
        hist = datos.get("historial") if isinstance(datos.get("historial"), list) else []
        hist.append(
            {
                "cuando": datetime.now().astimezone().isoformat(timespec="seconds"),
                "clave": clave,
                "de": anterior,
                "a": valor,
                "por": por,
            }
        )
        destino = settings.FICHERO_AJUSTES
        destino.parent.mkdir(parents=True, exist_ok=True)
        temporal = destino.with_suffix(".tmp")
        descriptor = os.open(temporal, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as f:
            json.dump(
                {"valores": valores, "historial": hist[-MAX_HISTORIAL * 5 :]}, f, ensure_ascii=False
            )
        os.replace(temporal, destino)
    log.warning("Ajuste cambiado desde el panel: %s %r -> %r", clave, anterior, valor)
    return anterior, valor


def _resumen_cerebro(perfil: str) -> str:
    from fabrica.perfiles import ficha

    try:
        c = ficha.cargar(perfil).cerebro
    except ficha.FichaInvalida:
        return "Sin dato"
    if c is None:
        return "Sin configurar"
    estado = "Activo" if c.activo else "Inactivo"
    return f"{estado} ({', '.join(c.carpetas)})" if c.carpetas else estado


def vista(a: Settings, perfil: str) -> dict:
    """Todo lo de la página de ajustes. Las claves solo aparecen como definidas o no, nunca su valor."""
    propios = settings.ajustes_del_panel()
    interruptores = [
        {
            "clave": k,
            "etiqueta": META[k]["etiqueta"],
            "descripcion": META[k]["descripcion"],
            "valor": getattr(a, k),
            "origen": "elegido en el panel" if k in propios else "entorno o valor por defecto",
            "tipo": "modo" if k == "publicacion_modo" else "interruptor",
        }
        for k in INTERRUPTORES
    ]
    try:
        proveedor, listo = proveedor_activo(a)[0], proveedor_listo(a)
    except ValueError:
        proveedor, listo = a.llm_proveedor or "sin elegir", False
    from fabrica.panel.datos import bot_de_perfil

    return {
        "interruptores": interruptores,
        "bot": bot_de_perfil(perfil),
        "datos": [
            ("Zona horaria", a.zona_horaria),
            ("Entrega nocturna (cron)", a.cron_nocturno),
            ("Hora de publicación", a.hora_publicacion),
            ("Vigilancia de competencia (cron)", a.cron_vigilancia),
            ("Revisión de competidores (cron)", a.cron_descubrimiento),
            ("Edición del vídeo largo (cron)", a.cron_video_largo),
            ("Días hasta que caduca una aprobación", a.dias_caducidad_aprobacion),
            ("Proveedor de modelos", proveedor),
            ("Cerebro del perfil", _resumen_cerebro(perfil)),
            ("Puerto del panel", a.puerto_panel),
        ],
        "claves": [
            ("Base de datos", base_viva(a)),
            (f"Modelos ({proveedor})", listo),
            ("YouTube", bool(a.youtube_api_key)),
            ("Búsqueda web (Brave)", bool(a.brave_api_key)),
            ("SocialBu", bool(a.socialbu_api_key)),
            ("Linkpost", bool(a.linkpost_api_key)),
            ("Voz (ElevenLabs)", bool(a.elevenlabs_api_key and a.elevenlabs_voice_id)),
            ("Cerebro MCP (AgoraOne)", bool(a.cerebro_mcp_comando)),
        ],
        "historial": historial(),
        "guias": guias_config.estado(perfil),
        "publicacion": publicacion_config.estado(perfil),
    }


def _aplicar_programacion() -> None:
    from fabrica.orquestacion.programacion import aplicar_nocturna

    aplicar_nocturna()


@dataclass
class OperacionesAjustes:
    """Lo que el panel lee y cambia; los tests lo sustituyen sin tocar ficheros ni DBOS."""

    leer: Callable[[str], dict] = lambda perfil: vista(cargar(), perfil)
    guardar: Callable[[str, Any], tuple[Any, Any]] = guardar
    actual: Callable[[str], Any] = lambda clave: getattr(cargar(), clave)
    aplicar_programacion: Callable[[], None] = _aplicar_programacion
    almacen_guias: guias.OperacionesGuias = field(default_factory=guias.OperacionesGuias)
    publicacion: servicio_publicacion.OperacionesPublicacion = field(
        default_factory=servicio_publicacion.OperacionesPublicacion
    )


AVISOS = {
    "hecho": ("ok", "Cambio guardado y aplicado."),
    "igual": ("ok", "Ya estaba así: no hay nada que cambiar."),
    "sinaplicar": (
        "error",
        "Se ha guardado, pero no se pudo aplicar la programación al momento. Se aplicará al reiniciar el servicio.",
    ),
    "invalido": ("error", "Ese ajuste o ese valor no se puede cambiar desde el panel."),
    "error": ("error", "No se pudo guardar. Inténtalo de nuevo."),
    "publicacion": (
        "ok",
        "Servicio de publicación guardado. Usa «Probar conexión» para comprobar Linkpost.",
    ),
    "guias": ("ok", "Guías en PDF guardadas. Usa «Probar conexión» para comprobarlas."),
}


def _valor(texto: str | None) -> Any:
    return VALORES_FORMULARIO.get(texto or "", None)


def _explicacion(clave: str, valor: Any) -> str:
    m = META[clave]
    if clave == "publicacion_modo":
        return m["al_programar"] if valor == "programar" else m["al_borrador"]
    return m["al_activar"] if valor else m["al_desactivar"]


def crear_router(plantillas: Jinja2Templates, op: OperacionesAjustes) -> APIRouter:
    r = APIRouter()

    def pagina(request: Request, nombre: str, **contexto):
        return plantillas.TemplateResponse(request, nombre, {"pagina": "ajustes", **contexto})

    def volver(perfil: str, codigo: str) -> RedirectResponse:
        return RedirectResponse(f"/p/{perfil}/ajustes?aviso={codigo}", status_code=303)

    async def mostrar(
        request: Request,
        perfil: str,
        status_code: int = 200,
        guias: dict | None = None,
        publicacion: dict | None = None,
    ):
        try:
            datos = await run_in_threadpool(op.leer, perfil)
            error = None
            if guias and datos is not None:
                base = datos.get("guias", {})
                datos["guias"] = {
                    **base,
                    **guias,
                    # Los indicadores de secreto definido vienen del perfil, no del formulario.
                    **{
                        k: {**base.get(k, {}), **guias[k]}
                        for k in ("bunny", "drive")
                        if isinstance(guias.get(k), dict)
                    },
                }
            if publicacion and datos is not None:
                datos["publicacion"] = {**datos.get("publicacion", {}), **publicacion}
        except Exception as e:  # noqa: BLE001
            log.warning("El panel no pudo leer los ajustes: %s", e)
            datos, error = None, "No se han podido leer los ajustes."
        respuesta = pagina(
            request,
            "ajustes.html",
            v=datos,
            error=error,
            aviso=AVISOS.get(request.query_params.get("aviso", "")),
        )
        respuesta.status_code = status_code
        return respuesta

    @r.get("/ajustes", response_class=HTMLResponse)
    async def lista(request: Request, perfil: str):
        return await mostrar(request, perfil)

    r.include_router(guias.crear_router(op.almacen_guias, mostrar))
    r.include_router(servicio_publicacion.crear_router(op.publicacion, mostrar))

    @r.get("/ajustes/{clave}/confirmar", response_class=HTMLResponse)
    def confirmar(request: Request, perfil: str, clave: str):
        valor = _valor(request.query_params.get("valor"))
        permitidos = INTERRUPTORES.get(clave)
        if permitidos is None or not any(valor == v and type(valor) is type(v) for v in permitidos):
            return volver(perfil, "invalido")
        return pagina(
            request,
            "confirmar_ajuste.html",
            clave=clave,
            etiqueta=META[clave]["etiqueta"],
            valor_form=request.query_params["valor"],
            explicacion=_explicacion(clave, valor),
            actual=op.actual(clave),
        )

    @r.post("/ajustes/{clave}")
    async def cambiar(request: Request, perfil: str, clave: str) -> RedirectResponse:
        from urllib.parse import parse_qs

        datos = parse_qs((await request.body()).decode("utf-8", "replace"))
        valor = _valor((datos.get("valor") or [""])[0])
        permitidos = INTERRUPTORES.get(clave)
        if permitidos is None or not any(valor == v and type(valor) is type(v) for v in permitidos):
            return volver(perfil, "invalido")
        try:
            if await run_in_threadpool(op.actual, clave) == valor:
                return volver(perfil, "igual")
            await run_in_threadpool(op.guardar, clave, valor)
        except Exception:
            log.exception("No se pudo guardar el ajuste %s", clave)
            return volver(perfil, "error")
        if clave == "corrida_nocturna_activa":
            try:
                await run_in_threadpool(op.aplicar_programacion)
            except Exception:
                log.exception("Guardado, pero no se pudo aplicar la programación nocturna")
                return volver(perfil, "sinaplicar")
        return volver(perfil, "hecho")

    return r
