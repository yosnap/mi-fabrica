"""Conversión de valores entre Python y las columnas SQLite.

SQLite no tiene tipos de fecha, decimal ni lista: las fechas son texto ISO 8601 en UTC con
milisegundos y `Z` (el formato del valor por defecto del esquema, que se ordena como texto), los
importes son REAL y las listas y diccionarios, JSON en texto. Estas funciones son la frontera.
"""

import json
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

# Misma expresión que el valor por defecto de las columnas de fecha del esquema.
AHORA_SQL = "strftime('%Y-%m-%dT%H:%M:%fZ', 'now')"

# Los importes se guardan como REAL; al leerlos se redondea para quitar el ruido binario.
_DECIMALES_IMPORTE = 10


def a_iso(valor: datetime | date | str | None) -> str | None:
    """Texto ISO 8601 UTC de una fecha u hora. Un `datetime` sin zona se toma como UTC.

    Un `date` (sin hora) queda como `AAAA-MM-DD`; un texto se deja tal cual."""
    if valor is None or isinstance(valor, str):
        return valor
    if isinstance(valor, datetime):
        valor = valor.replace(tzinfo=UTC) if valor.tzinfo is None else valor.astimezone(UTC)
        return valor.strftime("%Y-%m-%dT%H:%M:%S.") + f"{valor.microsecond // 1000:03d}Z"
    return valor.isoformat()


def de_iso(texto: str | None) -> datetime | None:
    """`datetime` con zona (UTC) a partir del texto de la base; None si no hay valor."""
    if texto is None:
        return None
    valor = datetime.fromisoformat(texto)
    return valor.replace(tzinfo=UTC) if valor.tzinfo is None else valor


def a_real(importe: Decimal | float | None) -> float | None:
    return None if importe is None else float(importe)


def a_decimal(valor: float | str | None) -> Decimal:
    """Importe leído de la base como `Decimal`; un valor ausente cuenta como cero."""
    if valor is None:
        return Decimal(0)
    return Decimal(str(round(float(valor), _DECIMALES_IMPORTE)))


def a_json(valor: Any) -> str:
    return json.dumps(valor, ensure_ascii=False)


def de_json(texto: str | None, defecto: Any = None) -> Any:
    """Valor de una columna JSON; `defecto` si está vacía."""
    return defecto if texto is None else json.loads(texto)
