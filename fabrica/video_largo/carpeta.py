"""Detección de vídeos nuevos en la carpeta vigilada."""

import hashlib
import re
import time
from pathlib import Path

# Un vídeo que aún se está copiando cambia de tamaño: se espera a que lleve quieto este tiempo.
QUIETO_MINIMO_S = 300


# La skill trata `video*.mp4` como una grabación de Zoom y trabaja en la propia carpeta; y varios de estos
# caracteres rompen comandos de shell que lanza. Se pide renombrar el fichero en vez de procesarlo.
_NOMBRE_ZOOM = re.compile(r"video\d*\.mp4", re.IGNORECASE)
_CARACTERES_PELIGROSOS = set("$`\"'\\;&|<>*?!#{}[]()~")


def nombre_valido(nombre: str) -> bool:
    return not _NOMBRE_ZOOM.fullmatch(nombre) and not (set(nombre) & _CARACTERES_PELIGROSOS)


def candidatos(carpeta: Path, ahora: float | None = None) -> list[Path]:
    """Los .mp4 de primer nivel que llevan quietos el tiempo mínimo, sin filtrar por nombre."""
    return _quietos(carpeta, ahora)


def videos_nuevos(carpeta: Path, ahora: float | None = None) -> list[Path]:
    """Los candidatos con un nombre que se puede procesar."""
    return [v for v in _quietos(carpeta, ahora) if nombre_valido(v.name)]


def _quietos(carpeta: Path, ahora: float | None = None) -> list[Path]:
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


# DBOS no vuelve a ejecutar un flujo con un identificador ya usado, ni siquiera si terminó en error.
ESTADOS_REINTENTABLES = ("ERROR", "CANCELLED", "MAX_RECOVERY_ATTEMPTS_EXCEEDED")


def id_para_encargo(base: str, estados: dict[str, str]) -> str | None:
    """El identificador con el que encargar la edición, o None si ya está en marcha o terminó bien.
    `estados` es {identificador: estado} de los intentos anteriores. Tras un fallo se usa un sufijo."""
    if not estados:
        return base
    if any(e not in ESTADOS_REINTENTABLES for e in estados.values()):
        return None
    return f"{base}-{len(estados) + 1}"
