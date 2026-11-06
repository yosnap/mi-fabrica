"""Detección de vídeos nuevos en la carpeta vigilada."""

import hashlib
import time
from pathlib import Path

# Un vídeo que aún se está copiando cambia de tamaño: se espera a que lleve quieto este tiempo.
QUIETO_MINIMO_S = 300


def videos_nuevos(carpeta: Path, ahora: float | None = None) -> list[Path]:
    """Los .mp4 de primer nivel que llevan quietos el tiempo mínimo. Las subcarpetas (trabajo en curso y
    archivo) no cuentan, y se ignoran los ficheros ocultos (`._*` de macOS, `.tmp`)."""
    if not carpeta.is_dir():
        return []
    ahora = time.time() if ahora is None else ahora
    nuevos = [
        f
        for f in carpeta.iterdir()
        if f.is_file()
        and f.suffix.lower() == ".mp4"
        and not f.name.startswith(".")
        and ahora - f.stat().st_mtime >= QUIETO_MINIMO_S
    ]
    return sorted(nuevos)


def id_flujo(video: Path) -> str:
    """Identificador estable del vídeo: es la clave de idempotencia del flujo en DBOS."""
    st = video.stat()
    huella = hashlib.sha256(f"{video.name}|{st.st_size}|{int(st.st_mtime)}".encode()).hexdigest()
    return f"video-largo-{huella[:16]}"
