"""Nombres y formas compartidas entre el flujo, el bot y la línea de comandos."""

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


def carpeta_de_corrida(artefactos_dir: Path, run_id: str) -> Path:
    """Carpeta de lo producido por una corrida nueva: `<artefactos>/<perfil>/<run_id>`.

    Las rutas guardadas en base son relativas a `artefactos_dir`, así que las corridas antiguas
    (`<artefactos>/<run_id>`) siguen abriéndose."""
    return artefactos_dir / ficha.activo() / run_id


def mensaje_aprobacion(decision: str, por: str, canal: str) -> dict[str, str]:
    if decision not in DECISIONES:
        raise ValueError(f"Decisión desconocida: {decision}")
    return {
        "decision": decision,
        "por": por,
        "canal": canal,
        "en": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
