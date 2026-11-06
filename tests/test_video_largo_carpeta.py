import os

from fabrica.video_largo.carpeta import QUIETO_MINIMO_S, id_flujo, videos_nuevos


def _crear(ruta, mtime):
    ruta.write_bytes(b"x" * 10)
    os.utime(ruta, (mtime, mtime))
    return ruta


def test_solo_los_mp4_de_primer_nivel_que_llevan_quietos(tmp_path):
    ahora = 1_000_000.0
    listo = _crear(tmp_path / "taller.mp4", ahora - QUIETO_MINIMO_S - 1)
    _crear(tmp_path / "copiando.mp4", ahora - 5)
    _crear(tmp_path / "._taller.mp4", ahora - QUIETO_MINIMO_S - 1)
    _crear(tmp_path / "notas.txt", ahora - QUIETO_MINIMO_S - 1)
    (tmp_path / "publicados").mkdir()
    _crear(tmp_path / "publicados" / "viejo.mp4", ahora - QUIETO_MINIMO_S - 1)
    assert videos_nuevos(tmp_path, ahora) == [listo]


def test_carpeta_inexistente_no_da_error(tmp_path):
    assert videos_nuevos(tmp_path / "no-existe") == []


def test_el_id_del_flujo_es_estable_y_cambia_con_el_contenido(tmp_path):
    video = _crear(tmp_path / "a.mp4", 1_000_000.0)
    primero = id_flujo(video)
    assert primero == id_flujo(video)
    assert primero.startswith("video-largo-")
    video.write_bytes(b"x" * 20)
    assert id_flujo(video) != primero
