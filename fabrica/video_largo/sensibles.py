"""Lectura de `sensibles.tsv` para el aviso: qué tipos de dato aparecieron y cuántos, sin mostrar valores."""

from collections import Counter
from pathlib import Path


def resumen_sensibles(tsv: Path) -> str:
    """«clave OpenAI ×2, correo ×5 …» o vacío. El fichero ya trae los valores tapados; aquí solo se cuentan."""
    if not tsv.exists():
        return ""
    filas = tsv.read_text(encoding="utf-8").splitlines()[1:]
    tipos = Counter(
        (campos[1], campos[2]) for campos in (f.split("\t") for f in filas) if len(campos) >= 3
    )
    pantalla = [f"{t} ×{n}" for (o, t), n in tipos.most_common() if o == "pantalla"]
    voz = sum(n for (o, _), n in tipos.items() if o == "voz")
    partes = []
    if pantalla:
        partes.append("En pantalla: " + ", ".join(pantalla))
    if voz:
        partes.append(f"Menciones habladas de claves o contraseñas: {voz}")
    return ". ".join(partes)
