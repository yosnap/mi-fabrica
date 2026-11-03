"""Nombres y formas compartidas entre el flujo, el bot y la línea de comandos."""

from datetime import date, datetime

COLA = "fabrica"
TEMA_APROBACION = "aprobacion"
DECISIONES = ("aprobado", "rechazado", "aprobado_sin_video")


def run_id_para(fecha: date, sufijo: str = "") -> str:
    """Un identificador por noche: es la clave de idempotencia del flujo."""
    return f"fabrica-{fecha.isoformat()}{('-' + sufijo) if sufijo else ''}"


def mensaje_aprobacion(decision: str, por: str, canal: str) -> dict[str, str]:
    if decision not in DECISIONES:
        raise ValueError(f"Decisión desconocida: {decision}")
    return {
        "decision": decision,
        "por": por,
        "canal": canal,
        "en": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
