import json
import os
from types import SimpleNamespace

from fabrica.video_largo import proceso
from fabrica.video_largo.proceso import Resultado, aviso, nombre_de, palabras_dudosas
from fabrica.video_largo.sensibles import resumen_sensibles


def _video(tmp_path, nombre="Taller_agentes  MCP.mp4"):
    v = tmp_path / nombre
    v.write_bytes(b"x")
    os.utime(v, (1_793_000_000, 1_793_000_000))  # 2026-10-26
    return v


def test_el_nombre_lleva_titulo_y_fecha(tmp_path):
    assert nombre_de(_video(tmp_path)) == "Taller agentes MCP 2026-10-26"


def test_preparar_solo_la_primera_vez(tmp_path, monkeypatch):
    video = _video(tmp_path)
    llamadas = []
    monkeypatch.setattr(proceso, "lanzar", lambda *a, **k: llamadas.append(a))
    ajustes = SimpleNamespace(directos_skill_dir=tmp_path)
    proceso.preparar(ajustes, video)
    assert llamadas[0][1:] == ("preparar", str(video), "--nombre", nombre_de(video))
    (tmp_path / video.stem / "analisis").mkdir(parents=True)
    (tmp_path / video.stem / "analisis" / "estado.json").write_text("{}")
    proceso.preparar(ajustes, video)
    assert len(llamadas) == 1


def test_publicar_sube_privado_archiva_y_resume(tmp_path, monkeypatch):
    video = _video(tmp_path)
    ajustes = SimpleNamespace(directos_skill_dir=tmp_path / "skill", video_largo_dir=tmp_path)
    destino = tmp_path / "publicados" / nombre_de(video)
    pedidos = []

    def falso(skill, paso, *args, **kw):
        pedidos.append((paso, args))
        (destino / "analisis").mkdir(parents=True)
        (destino / "analisis" / "estado.json").write_text(
            json.dumps({"publicado": {"url": "https://youtu.be/abc"}})
        )
        (destino / "analisis" / "sensibles.tsv").write_text(
            "tiempo\torigen\ttipo\tvalor\tdetalle\n0:00:10\tpantalla\tcorreo\tpa…\tf1\n"
        )
        (destino / "analisis" / "glosario.tsv").write_text(
            "Detectado\tVeces\tPropuesta\tContexto\nmoodt\t3\tMoodT\t…\n"
        )
        return ""

    monkeypatch.setattr(proceso, "lanzar", falso)
    monkeypatch.setattr(proceso, "duracion", lambda ruta: 5400.0)
    r = proceso.publicar(ajustes, video, "Mi título", tmp_path / "m.jpg")
    paso, args = pedidos[0]
    assert paso == "publicar"
    assert args[args.index("--privacidad") + 1] == "private"
    assert args[args.index("--miniatura") + 1] == str(tmp_path / "m.jpg")
    assert r.url == "https://youtu.be/abc"
    assert (destino / video.name).exists() and not video.exists()
    assert r.sensibles == "En pantalla: correo ×1"
    assert r.dudosas == ["«moodt» → MoodT"]


def test_el_aviso_no_muestra_valores_y_dice_que_lo_publicas_tu(tmp_path):
    r = Resultado(
        "Título", "https://youtu.be/abc", 5400, tmp_path, "En pantalla: IP ×2", ["«a» → B"]
    )
    texto = aviso(r)
    assert "90 min" in texto and "privado" in texto and "https://youtu.be/abc" in texto
    assert "En pantalla: IP ×2" in texto and "«a» → B" in texto
    assert "publícalo tú" in texto


def test_sin_hallazgos_el_resumen_queda_vacio(tmp_path):
    assert resumen_sensibles(tmp_path / "no-existe.tsv") == ""
    assert palabras_dudosas(tmp_path / "no-existe.tsv") == []
