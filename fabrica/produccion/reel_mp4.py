"""Montaje del reel: diapositivas sobre fondo de marca, voz y subtítulos quemados, con ffmpeg."""

import json
import logging
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

from PIL import Image

from fabrica import marca
from fabrica.produccion.zona_segura import ALTO, ANCHO
from fabrica.voz.elevenlabs import Palabra

log = logging.getLogger("fabrica.reel")

FPS = 30
COLA_S = 0.5  # silencio tras la última palabra
FUNDIDO_S = 0.3
DURACION_MIN, DURACION_MAX = 30.0, 45.0
# Las diapositivas van arriba; los subtítulos quedan sobre su parte inferior, dentro de la zona segura.
DIAPOSITIVA_Y = 140
_FFMPEG = shutil.which("ffmpeg") or "/opt/homebrew/bin/ffmpeg"
_FFPROBE = shutil.which("ffprobe") or "/opt/homebrew/bin/ffprobe"


class ErrorMontaje(RuntimeError):
    pass


@dataclass(frozen=True)
class Verificacion:
    duracion: float
    ancho: int
    alto: int
    con_audio: bool
    avisos: list[str]


def tramos_diapositivas(
    palabras: list[Palabra], palabras_por_fragmento: list[int], duracion_total: float
) -> list[tuple[float, float]]:
    """(inicio, fin) de cada diapositiva: entra con la primera palabra de su fragmento."""
    if sum(palabras_por_fragmento) != len(palabras):
        raise ErrorMontaje(
            f"Los fragmentos suman {sum(palabras_por_fragmento)} palabras y la voz trae {len(palabras)}"
        )
    inicios: list[float] = []
    indice = 0
    for n in palabras_por_fragmento:
        inicios.append(0.0 if not inicios else palabras[indice].inicio)
        indice += n
    fines = [*inicios[1:], duracion_total]
    return list(zip(inicios, fines, strict=True))


def duracion_de(ruta: Path) -> float:
    r = subprocess.run(
        [_FFPROBE, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(ruta)],
        capture_output=True,
        text=True,
        check=False,
    )
    try:
        return float(r.stdout.strip())
    except ValueError:
        raise ErrorMontaje(
            f"ffprobe no pudo medir {ruta.name}: {r.stderr.strip()[-300:]}"
        ) from None


def fondo_de_marca() -> Image.Image:
    """Lienzo vertical oscuro con un resplandor violeta arriba y otro magenta abajo."""
    lienzo = Image.new("RGB", (ANCHO, ALTO), marca.FONDO)
    brillo = Image.radial_gradient("L").point(lambda v: max(0, 255 - v)).resize((1400, 1400))
    for color, centro_y in ((marca.VIOLETA, 0), (marca.MAGENTA, ALTO)):
        mascara = brillo.point(lambda v: v * 0.45)
        lienzo.paste(
            Image.new("RGB", mascara.size, color), (ANCHO // 2 - 700, centro_y - 700), mascara
        )
    return lienzo


def fotograma(diapositiva: Path, fondo: Image.Image) -> Image.Image:
    """La diapositiva centrada en horizontal sobre el fondo de marca."""
    img = Image.open(diapositiva).convert("RGB")
    lienzo = fondo.copy()
    lienzo.paste(img, ((ANCHO - img.width) // 2, DIAPOSITIVA_Y))
    return lienzo


def _filtro(duraciones: list[float], fundido: float) -> str:
    """Encadena las imágenes con fundidos; cada una entra con la primera palabra de su fragmento."""
    n = len(duraciones)
    if n == 1:
        return "[0:v]null[enc]"
    pasos: list[str] = []
    previo, acumulado = "[0:v]", duraciones[0]
    for i in range(1, n):
        salida = "[enc]" if i == n - 1 else f"[x{i}]"
        pasos.append(
            f"{previo}[{i}:v]xfade=transition=fade:duration={fundido}:offset={acumulado:.3f}{salida}"
        )
        previo, acumulado = salida, acumulado + duraciones[i]
    return ";".join(pasos)


def verificar(
    ruta: Path, minimo: float = DURACION_MIN, maximo: float = DURACION_MAX
) -> Verificacion:
    r = subprocess.run(
        [
            _FFPROBE,
            "-v",
            "error",
            "-show_entries",
            "stream=codec_type,width,height:format=duration",
            "-of",
            "json",
            str(ruta),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if r.returncode != 0:
        raise ErrorMontaje(f"ffprobe no pudo leer el reel: {r.stderr.strip()[-300:]}")
    datos = json.loads(r.stdout)
    video = next((s for s in datos["streams"] if s["codec_type"] == "video"), {})
    con_audio = any(s["codec_type"] == "audio" for s in datos["streams"])
    duracion = float(datos["format"]["duration"])
    ancho, alto = video.get("width", 0), video.get("height", 0)
    avisos: list[str] = []
    if not minimo <= duracion <= maximo:
        avisos.append(f"Duración de {duracion:.1f} s fuera de {minimo:.0f}-{maximo:.0f} s")
    if (ancho, alto) != (ANCHO, ALTO):
        raise ErrorMontaje(f"El reel mide {ancho}x{alto} y debe medir {ANCHO}x{ALTO}")
    if not con_audio:
        raise ErrorMontaje("El reel no tiene pista de audio")
    for aviso in avisos:
        log.warning(aviso)
    return Verificacion(duracion, ancho, alto, con_audio, avisos)


def montar(
    diapositivas: list[Path],
    tramos: list[tuple[float, float]],
    audio: Path,
    ass: Path,
    destino: Path,
    pantalla_completa: bool = False,
) -> Verificacion:
    """Compone el MP4 (H.264 + AAC, 1080x1920, 30 fps) y lo verifica con ffprobe.

    Con `pantalla_completa` las imágenes ya son 1080x1920 y se usan tal cual, sin el fondo de marca."""
    if len(diapositivas) != len(tramos) or not diapositivas:
        raise ErrorMontaje("Debe haber un tramo por diapositiva")
    # ffmpeg se ejecuta junto al .ass: con rutas relativas no encontraría el resto de ficheros.
    diapositivas = [d.resolve() for d in diapositivas]
    audio, ass, destino = audio.resolve(), ass.resolve(), destino.resolve()
    destino.parent.mkdir(parents=True, exist_ok=True)
    duraciones = [fin - ini for ini, fin in tramos]
    total = tramos[-1][1]
    fundido = min(FUNDIDO_S, min(duraciones) / 2)
    fondo = None if pantalla_completa else fondo_de_marca()
    with tempfile.TemporaryDirectory() as tmp:
        cmd = [_FFMPEG, "-y", "-v", "error"]
        for i, (diap, dur) in enumerate(zip(diapositivas, duraciones, strict=True)):
            marco = Path(tmp) / f"marco-{i:02d}.png"
            (Image.open(diap).convert("RGB") if fondo is None else fotograma(diap, fondo)).save(
                marco
            )
            # Todas menos la última siguen un fundido más para que la siguiente entre sobre ellas.
            largo = dur + (fundido if i < len(diapositivas) - 1 else 0)
            cmd += ["-loop", "1", "-framerate", str(FPS), "-t", f"{largo:.3f}", "-i", str(marco)]
        cmd += ["-i", str(audio)]
        filtro = (
            _filtro(duraciones, fundido) + f";[enc]subtitles=filename={ass.name},format=yuv420p[v]"
        )
        cmd += [
            "-filter_complex", filtro,
            "-map", "[v]", "-map", f"{len(diapositivas)}:a",
            "-af", "loudnorm=I=-16:TP=-1.5:LRA=11,apad", "-ac", "2", "-t", f"{total:.3f}", "-r", str(FPS),
            "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart",
            str(destino),
        ]  # fmt: skip
        r = subprocess.run(cmd, capture_output=True, text=True, check=False, cwd=ass.parent)
    if r.returncode != 0:
        raise ErrorMontaje(f"ffmpeg falló: {r.stderr.strip()[-500:]}")
    return verificar(destino)
