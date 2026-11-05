import itertools
import subprocess
from pathlib import Path

import pytest
from PIL import Image

from fabrica.produccion import reel_mp4
from fabrica.produccion.reel_ass import generar_ass
from fabrica.produccion.reel_mp4 import ErrorMontaje, montar, tramos_diapositivas
from fabrica.voz.elevenlabs import Palabra


def _palabras(n: int, paso: float = 0.5):
    return [Palabra(f"p{i}", i * paso, i * paso + 0.4) for i in range(n)]


def test_cada_diapositiva_entra_con_la_primera_palabra_de_su_fragmento():
    tramos = tramos_diapositivas(_palabras(6), [2, 3, 1], 3.5)
    assert tramos == [(0.0, 1.0), (1.0, 2.5), (2.5, 3.5)]


def test_los_tramos_cubren_toda_la_duracion_sin_huecos():
    tramos = tramos_diapositivas(_palabras(8), [3, 3, 2], 5.0)
    assert tramos[0][0] == 0 and tramos[-1][1] == 5.0
    assert all(a[1] == b[0] for a, b in itertools.pairwise(tramos))


def test_fragmentos_que_no_cuadran_con_las_palabras_son_error():
    with pytest.raises(ErrorMontaje):
        tramos_diapositivas(_palabras(5), [2, 2], 3.0)


def _ffprobe(ruta, entradas):
    return subprocess.run(
        [reel_mp4._FFPROBE, "-v", "error", "-show_entries", entradas, "-of", "csv=p=0", str(ruta)],
        capture_output=True,
        text=True,
        check=True,
    ).stdout


def test_monta_el_mp4_con_ffmpeg_real(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)  # rutas relativas, como las de los artefactos
    diapositivas = []
    for i, color in enumerate(("#ae00ff", "#ff008c", "#222266")):
        ruta = Path(f"s{i}.png")
        Image.new("RGB", (1080, 1350), color).save(ruta)
        diapositivas.append(ruta)
    audio = Path("voz.mp3")
    subprocess.run(
        [reel_mp4._FFMPEG, "-y", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=300:duration=4",
         str(audio)],
        check=True,
    )  # fmt: skip
    palabras = _palabras(8)
    total = reel_mp4.duracion_de(audio) + reel_mp4.COLA_S
    tramos = tramos_diapositivas(palabras, [3, 3, 2], total)
    ass = Path("reel.ass")
    ass.write_text(generar_ass(palabras, total), encoding="utf-8")
    destino = Path("salida") / "reel.mp4"

    res = montar(diapositivas, tramos, audio, ass, destino)

    assert (res.ancho, res.alto, res.con_audio) == (1080, 1920, True)
    assert res.duracion == pytest.approx(total, abs=0.15)
    assert any("fuera de" in a for a in res.avisos)  # 4,5 s: avisa pero no falla
    flujos = _ffprobe(destino, "stream=codec_name,pix_fmt,r_frame_rate")
    assert "h264" in flujos and "yuv420p" in flujos and "30/1" in flujos and "aac" in flujos
