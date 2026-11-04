"""Une varios trozos de audio con una pausa entre ellos, con ffmpeg."""

import subprocess
import tempfile
from pathlib import Path


class ErrorUnion(RuntimeError):
    pass


def _duracion(ruta: Path) -> float:
    r = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(ruta)],
        capture_output=True,
        text=True,
        check=False,
    )
    try:
        return float(r.stdout.strip())
    except ValueError:
        raise ErrorUnion("No se pudo medir la duración de un trozo de audio") from None


def unir_con_pausas(audios: list[bytes], pausa: float) -> tuple[bytes, list[float]]:
    """Devuelve el mp3 unido y el segundo en que empieza cada trozo.

    Entre un trozo y el siguiente se añade `pausa` segundos de silencio (no tras el último).
    """
    if not audios:
        raise ErrorUnion("No hay audio que unir")
    with tempfile.TemporaryDirectory(prefix="union-voz-") as tmp:
        carpeta = Path(tmp)
        rutas = []
        for i, audio in enumerate(audios):
            ruta = carpeta / f"{i:02d}.mp3"
            ruta.write_bytes(audio)
            rutas.append(ruta)
        inicios, acumulado = [], 0.0
        for ruta in rutas:
            inicios.append(acumulado)
            acumulado += _duracion(ruta) + pausa
        entradas = [x for ruta in rutas for x in ("-i", str(ruta))]
        n = len(rutas)
        pasos = [f"[{i}:a]apad=pad_dur={pausa}[a{i}]" for i in range(n - 1)] + [
            f"[{n - 1}:a]anull[a{n - 1}]"
        ]
        union = "".join(f"[a{i}]" for i in range(n)) + f"concat=n={n}:v=0:a=1[s]"
        salida = carpeta / "union.mp3"
        r = subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-y",
                *entradas,
                "-filter_complex",
                ";".join([*pasos, union]),
                "-map",
                "[s]",
                "-c:a",
                "libmp3lame",
                "-b:a",
                "128k",
                "-ar",
                "44100",
                str(salida),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if r.returncode != 0 or not salida.exists():
            raise ErrorUnion(f"ffmpeg no pudo unir el audio: {r.stderr[-300:]}")
        return salida.read_bytes(), inicios
