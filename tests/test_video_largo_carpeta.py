import os

from fabrica.video_largo.carpeta import (
    QUIETO_MINIMO_S,
    id_flujo,
    id_para_encargo,
    nombre_valido,
    videos_nuevos,
)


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


def test_no_se_procesan_los_nombres_de_zoom_ni_con_caracteres_de_shell(tmp_path):
    ahora = 1_000_000.0
    for nombre in ("video1.mp4", "VIDEO22.mp4", "taller $(x).mp4", "l'taller.mp4", "bueno.mp4"):
        _crear(tmp_path / nombre, ahora - QUIETO_MINIMO_S - 1)
    assert [v.name for v in videos_nuevos(tmp_path, ahora)] == ["bueno.mp4"]
    assert nombre_valido("Taller agentes MCP 2026-10-26 ñ.mp4")
    assert not nombre_valido("a`b.mp4")


def test_reencargar_tras_un_fallo_usa_otro_identificador():
    assert id_para_encargo("v", {}) == "v"
    assert id_para_encargo("v", {"v": "ERROR"}) == "v-2"
    assert id_para_encargo("v", {"v": "ERROR", "v-2": "CANCELLED"}) == "v-3"
    assert id_para_encargo("v", {"v": "SUCCESS"}) is None
    assert id_para_encargo("v", {"v": "ERROR", "v-2": "PENDING"}) is None
