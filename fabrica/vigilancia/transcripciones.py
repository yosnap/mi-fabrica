"""Transcripción de un vídeo de YouTube a partir de sus subtítulos, con yt-dlp y sin clave.

Sirve para saber qué cuenta de verdad un vídeo de la competencia. Si no hay subtítulos o YouTube
no responde devuelve None: quien llama sigue sin ella.
"""

import json
import logging
import subprocess
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path
from urllib.parse import urlparse

log = logging.getLogger("fabrica.vigilancia")

TIEMPO_MAXIMO = 90
TEXTO_MAX = 14_000  # caracteres: unos quince minutos hablados, suficiente para ver la estructura
# Primero el audio original; pedir muchos idiomas a la vez hace que YouTube rechace la petición.
IDIOMAS = ("es-orig,en-orig", "es,en")
_DOMINIOS = {"youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be"}

# Recibe la URL, los idiomas y la carpeta donde yt-dlp deja los subtítulos; en los tests se sustituye.
Bajar = Callable[[str, str, Path], None]


def es_youtube(url: str) -> bool:
    partes = urlparse(url)
    return partes.scheme == "https" and partes.hostname in _DOMINIOS


def _bajar(url: str, idiomas: str, carpeta: Path) -> None:
    subprocess.run(
        [
            sys.executable,
            "-m",
            "yt_dlp",
            "--ignore-config",
            "--no-playlist",
            "--skip-download",
            "--write-subs",
            "--write-auto-subs",
            "--sub-langs",
            idiomas,
            "--sub-format",
            "json3",
            "--no-warnings",
            "-q",
            "-o",
            str(carpeta / "%(id)s"),
            "--",
            url,
        ],
        capture_output=True,
        timeout=TIEMPO_MAXIMO,
        check=False,
    )


def texto_de(json3: str) -> str:
    """El texto corrido de un fichero de subtítulos json3."""
    eventos = json.loads(json3).get("events", [])
    trozos = ("".join(s.get("utf8", "") for s in e.get("segs") or []) for e in eventos)
    return " ".join(" ".join(trozos).split())


def _elegido(carpeta: Path) -> Path | None:
    ficheros = sorted(carpeta.glob("*.json3"))
    en_espanol = [f for f in ficheros if ".es" in f.name]
    return (en_espanol or ficheros or [None])[0]


def transcripcion(url: str, bajar: Bajar | None = None, maximo: int = TEXTO_MAX) -> str | None:
    """El texto del vídeo, en español si lo hay, recortado a `maximo`; None si no se consigue."""
    if not es_youtube(url):
        return None
    for idiomas in IDIOMAS:
        with tempfile.TemporaryDirectory() as tmp:
            try:
                (bajar or _bajar)(url, idiomas, Path(tmp))
                fichero = _elegido(Path(tmp))
                texto = texto_de(fichero.read_text(encoding="utf-8")) if fichero else ""
            except (subprocess.TimeoutExpired, OSError, ValueError, AttributeError) as e:
                log.warning("Sin transcripción (%s)", type(e).__name__)
                return None
        if texto:
            return texto[:maximo]
    return None
