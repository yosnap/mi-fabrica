"""Nombres y formas compartidas entre el flujo, el bot y la línea de comandos."""

import re
from datetime import date, datetime
from pathlib import Path

from fabrica.perfiles import ficha

COLA = "fabrica"
TEMA_APROBACION = "aprobacion"
DECISIONES = ("aprobado", "rechazado", "aprobado_sin_video")


def run_id_para(perfil: str, fecha: date, sufijo: str = "") -> str:
    """Un identificador por perfil y noche: es la clave de idempotencia del flujo.

    Las corridas anteriores a los perfiles se llaman `fabrica-AAAA-MM-DD` y se conservan tal cual."""
    return f"fabrica-{ficha.validar_nombre(perfil)}-{fecha.isoformat()}{('-' + sufijo) if sufijo else ''}"


_RUN_ID_NUEVO = re.compile(r"fabrica-(?P<perfil>[a-z0-9-]{1,32}?)-\d{4}-\d{2}-\d{2}(?:-[a-z0-9]+)?")


def perfil_de_run_id(run_id: str) -> str:
    """Perfil al que pertenece una corrida: el que lleva su `run_id` nuevo.

    Los `run_id` anteriores a los perfiles (`fabrica-AAAA-MM-DD`, `short-...`) son de `codeia`."""
    m = _RUN_ID_NUEVO.fullmatch(run_id)
    return m["perfil"] if m else ficha.PERFIL_POR_DEFECTO


def carpeta_de_corrida(artefactos_dir: Path, run_id: str) -> Path:
    """Carpeta de lo producido por una corrida: `<artefactos>/<perfil>/<run_id>`.

    Si ya existe la carpeta antigua `<artefactos>/<run_id>` se sigue usando, para no regenerar
    la voz ni mezclar versiones de una corrida anterior a los perfiles."""
    antigua = artefactos_dir / run_id
    if antigua.exists():
        return antigua
    return artefactos_dir / perfil_de_run_id(run_id) / run_id


def mensaje_aprobacion(decision: str, por: str, canal: str) -> dict[str, str]:
    if decision not in DECISIONES:
        raise ValueError(f"Decisión desconocida: {decision}")
    return {
        "decision": decision,
        "por": por,
        "canal": canal,
        "en": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
