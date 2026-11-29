"""La banda de veredicto de una corrida: qué hay, qué falta y cuánto costó, sin inventar nada.

Todo sale de lo que la corrida ya tiene registrado (artefactos, publicaciones, guion, aprobaciones y
consumo). Si un dato no existe no se escribe: se dice que falta. Las plantillas solo pintan el
resultado; el cálculo vive aquí y se prueba sin base de datos.
"""

from decimal import Decimal
from typing import Any

TIPOS_VIDEO = ("reel", "short")
TIPOS_PDF = ("guia_pdf_1",)


def _tiene(archivos: list[dict], tipos: tuple[str, ...]) -> bool:
    return any(a.get("tipo") in tipos for a in archivos)


def control(guion: dict | None) -> dict[str, Any] | None:
    """Notas del control de calidad con su media; `None` si la corrida no tiene guion valorado."""
    if not guion or not guion.get("qc"):
        return None
    qc = guion["qc"]
    notas = qc.get("notas") or {}
    valores = [v for v in notas.values() if isinstance(v, int | float)]
    media = sum(valores) / len(valores) if valores else None
    return {
        "notas": [{"indicador": str(k).replace("_", " "), "valor": v} for k, v in notas.items()],
        "media": media,
        "superado": bool(guion.get("aprobado_qc")),
    }


def falta(datos: dict[str, Any]) -> list[str]:
    """Lo que aún no está para publicar, en el orden en que se echa en falta.

    Vídeo: existe uno real o la corrida se aprobó a sabiendas de dejarlo fuera. PDF: la guía solo se
    espera cuando la corrida tiene guion (los shorts no la producen). Textos: los que faltan por
    escribir, con su número cuando hay más de uno.
    """
    archivos = datos.get("archivos") or []
    publicaciones = datos.get("publicaciones") or []
    aprobaciones = datos.get("aprobaciones") or []
    pendiente: list[str] = []
    sin_video_aprobado = any(a.get("decision") == "aprobado_sin_video" for a in aprobaciones)
    if not _tiene(archivos, TIPOS_VIDEO) and not sin_video_aprobado:
        pendiente.append("vídeo")
    if datos.get("guion") and not _tiene(archivos, TIPOS_PDF):
        pendiente.append("PDF")
    if not publicaciones:
        pendiente.append("textos")
    else:
        sin_texto = sum(1 for p in publicaciones if not (p.get("texto") or "").strip())
        if sin_texto == 1:
            pendiente.append("1 texto")
        elif sin_texto > 1:
            pendiente.append(f"{sin_texto} textos")
    return pendiente


def coste(datos: dict[str, Any]) -> Decimal:
    """Suma de lo gastado por la corrida; cero si no hay consumo registrado."""
    return sum((Decimal(str(c["coste"])) for c in datos.get("costes") or []), Decimal(0))


def resumen(datos: dict[str, Any]) -> dict[str, Any]:
    return {
        "control": control(datos.get("guion")),
        "falta": falta(datos),
        "coste": coste(datos),
    }
