"""Aloja la guía en PDF de una corrida aprobada y guarda su enlace público.

Es idempotente (con URL guardada no se vuelve a subir) y nunca hace fallar la aprobación: si falta
configuración o la subida falla, el motivo queda anotado en la base para que el panel lo muestre."""

import hashlib
import logging
from pathlib import Path

from fabrica.estado import repositorio as repo
from fabrica.guia import almacen as almacenes
from fabrica.orquestacion.eventos import perfil_de_run_id
from fabrica.perfiles.claves import ClavesInvalidas, ajustes_de
from fabrica.perfiles.ficha import FichaInvalida
from fabrica.settings import cargar

log = logging.getLogger("fabrica.guia")
TIPO_GUIA = "guia_pdf_1"


def _ruta_guia(run_id: str) -> Path | None:
    artefactos = repo.artefactos_de(run_id, TIPO_GUIA)
    if not artefactos:
        return None
    base = cargar().artefactos_dir.resolve()
    ruta = (base / artefactos[0][0]).resolve()
    if not ruta.is_relative_to(base):
        raise almacenes.ErrorDeSubida("La guía registrada queda fuera de la carpeta de artefactos")
    return ruta


def _nombre_en_almacen(run_id: str, pdf: Path) -> str:
    # El hash del contenido evita adivinar el enlace y distingue versiones rehechas de la guía.
    return f"{run_id}-guia-{hashlib.sha256(pdf.read_bytes()).hexdigest()[:10]}.pdf"


def alojar_guia(run_id: str) -> str | None:
    """Sube la guía al almacén del perfil y devuelve su URL; None si no hay guía, almacén o subida.

    Los fallos de configuración y de subida se anotan y no se propagan."""
    previa = repo.guia_alojada(run_id)
    if previa and previa["url"]:
        return previa["url"]
    perfil = perfil_de_run_id(run_id)
    nombre = ""
    try:
        pdf = _ruta_guia(run_id)
        if pdf is None:
            return None
        nombre = almacenes.nombre_elegido(perfil)
        if not nombre:
            return None
        if not pdf.is_file():
            raise almacenes.ErrorDeSubida(
                "El PDF de la guía ya no está en la carpeta de artefactos"
            )
        url = almacenes.construir(nombre, ajustes_de(perfil)).subir(
            pdf, _nombre_en_almacen(run_id, pdf)
        )
    except (almacenes.AlmacenIncompleto, almacenes.ErrorDeSubida) as e:
        # Los mensajes propios nombran la variable que falta, nunca valores de claves.
        log.warning("La guía de %s no se ha subido: %s", run_id, e)
        repo.guardar_guia_alojada(run_id, nombre or "sin_elegir", error=str(e))
        return None
    except (ClavesInvalidas, FichaInvalida, OSError) as e:
        # Estos mensajes pueden llevar rutas locales: en la base solo un texto genérico.
        log.warning("La guía de %s no se ha subido: %s", run_id, e)
        if isinstance(e, OSError):
            general = "no se pudo leer un fichero necesario para subir la guía"
        elif isinstance(e, FichaInvalida):
            general = "la ficha del perfil no es válida"
        else:
            general = "no se pudo leer la configuración del perfil"
        repo.guardar_guia_alojada(run_id, nombre or "sin_elegir", error=general)
        return None
    repo.guardar_guia_alojada(run_id, nombre, url=url)
    return url


def alojar_al_aprobar(run_id: str) -> str | None:
    """Como `alojar_guia`, pero ningún fallo inesperado sale de aquí: aprobar no se pierde."""
    try:
        return alojar_guia(run_id)
    except Exception:
        log.exception("Fallo inesperado al alojar la guía de %s", run_id)
        return None
