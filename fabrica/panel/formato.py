"""Cómo se escriben en el panel los estados, los importes y las cifras: texto para personas, no de máquina."""

from decimal import ROUND_HALF_UP, Decimal
from typing import Any

ESTADOS = {
    "produciendo": "Produciendo",
    "esperando_aprobacion": "Esperando aprobación",
    "aprobada": "Aprobada",
    "aprobado": "Aprobado",
    "rechazado": "Rechazado",
    "aprobado_sin_video": "Aprobado sin vídeo",
    "publicando": "Publicando",
    "completada": "Completada",
    "fallida": "Fallida",
    "archivada": "Archivada",
    "cancelada": "Cancelada",
    "borrador": "Borrador",
    "enviando": "Enviando",
    "programada": "Programada",
    "publicada": "Publicada",
    "incierta": "Incierta",
    "propuesta": "Propuesta",
    "guardada": "Guardada",
    "producida": "Producida",
    "descartada": "Descartada",
    "propuesto": "Propuesto",
    "descartado": "Descartado",
}
# Icono de texto que acompaña al estado: el estado nunca se distingue solo por el color.
ICONOS = {
    "completada": "✓",
    "publicada": "✓",
    "aprobada": "✓",
    "guardada": "✓",
    "producida": "✓",
    "fallida": "✕",
    "incierta": "!",
    "cancelada": "–",
    "archivada": "–",
    "descartada": "–",
    "descartado": "–",
    "esperando_aprobacion": "…",
    "propuesta": "…",
    "propuesto": "…",
    "borrador": "…",
    "programada": "…",
}
TIPOS = {
    "necesidad": "Necesidad",
    "queja": "Queja",
    "aprendizaje": "Aprendizaje",
    "tendencia": "Tendencia",
    "ruido": "Ruido",
}


def estado(valor: Any) -> str:
    """«esperando_aprobacion» -> «Esperando aprobación». Un estado desconocido se muestra legible, sin guiones."""
    if not valor:
        return ""
    texto = str(valor)
    return ESTADOS.get(texto) or texto.replace("_", " ").capitalize()


def icono(valor: Any) -> str:
    return ICONOS.get(str(valor), "•")


def tipo(valor: Any) -> str:
    texto = str(valor or "")
    return TIPOS.get(texto) or texto.capitalize()


def usd(valor: Any) -> str:
    """Importe en dólares con dos decimales y coma: «1,25 USD». Menos de un céntimo: «menos de 0,01 USD»."""
    if valor is None:
        return ""
    importe = Decimal(valor)
    if 0 < importe < Decimal("0.01"):
        return "menos de 0,01 USD"
    return f"{importe:.2f}".replace(".", ",") + " USD"


def numero(valor: Any) -> str:
    """Entero con punto de millar; vacío si no hay dato (la celda dice qué falta, no una raya)."""
    if valor is None:
        return ""
    return f"{int(valor):,}".replace(",", ".")


def fecha(valor: Any, con_hora: bool = False) -> str:
    if valor is None:
        return ""
    return valor.strftime("%d/%m/%Y %H:%M" if con_hora else "%d/%m/%Y")


MESES_CORTOS = ("ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic")


def fecha_corta(valor: Any) -> str:
    """«29 nov»: la fecha que cabe en una lista sin arrastrar el año."""
    if valor is None:
        return ""
    return f"{valor.day} {MESES_CORTOS[valor.month - 1]}"


def nota(valor: Any) -> str:
    """Nota de 0 a 10 con coma y sin decimal cuando es entera: «7», «6,5». Sin dato, vacío."""
    if valor is None:
        return ""
    numero = Decimal(str(valor)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
    texto = f"{numero:.1f}".replace(".", ",")
    return texto.removesuffix(",0")


def tamano(valor: Any) -> str:
    """Tamaño de un fichero para leerlo: «512 KB», «1,2 MB». Sin dato, vacío."""
    if valor is None:
        return ""
    n = int(valor)
    if n >= 1024**2:
        return f"{n / 1024**2:.1f}".replace(".", ",").removesuffix(",0") + " MB"
    if n >= 1024:
        return f"{n / 1024:.1f}".replace(".", ",").removesuffix(",0") + " KB"
    return f"{n} B"
