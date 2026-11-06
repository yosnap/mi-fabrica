import json
import os
from types import SimpleNamespace

from fabrica.video_largo import proceso
from fabrica.video_largo.proceso import (
    Resultado,
    aviso,
    nombre_de,
    palabras_dudosas,
    resumen_cortes,
)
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


def test_un_reintento_vuelve_al_estado_de_antes_del_paso(tmp_path, monkeypatch):
    video = _video(tmp_path)
    carpeta = tmp_path / video.stem
    (carpeta / "analisis").mkdir(parents=True)
    estado, proyecto = carpeta / "analisis" / "estado.json", carpeta / f"{nombre_de(video)}.fcproj"
    estado.write_text("A")
    proyecto.write_text("PROYECTO-A")
    llamadas = []
    monkeypatch.setattr(proceso, "lanzar", lambda *a, **k: llamadas.append(a[1]))
    ajustes = SimpleNamespace(directos_skill_dir=tmp_path)
    proceso.paso(ajustes, video, "montar")  # primer intento: guarda copia y lanza
    proyecto.write_text("PROYECTO-A-A-MEDIO")  # el paso modificó el proyecto y falló
    estado.write_text("B")
    proceso.paso(ajustes, video, "montar")  # reintento: vuelve a la copia antes de lanzar
    assert (proyecto.read_text(), estado.read_text()) == ("PROYECTO-A", "A")
    assert llamadas == ["montar", "montar"]


def test_los_pasos_de_solo_lectura_no_guardan_copia(tmp_path, monkeypatch):
    video = _video(tmp_path)
    (tmp_path / video.stem / "analisis").mkdir(parents=True)
    monkeypatch.setattr(proceso, "lanzar", lambda *a, **k: None)
    proceso.paso(SimpleNamespace(directos_skill_dir=tmp_path), video, "transcribir")
    assert not list((tmp_path / video.stem / "analisis").glob("fabrica-antes-*"))


def test_preparar_borra_un_proyecto_a_medio_hacer(tmp_path, monkeypatch):
    video = _video(tmp_path)
    carpeta = tmp_path / video.stem
    carpeta.mkdir()
    huerfano = carpeta / f"{nombre_de(video)}.fcproj"
    huerfano.write_text("a medias")
    monkeypatch.setattr(proceso, "lanzar", lambda *a, **k: None)
    proceso.preparar(SimpleNamespace(directos_skill_dir=tmp_path), video)
    assert not huerfano.exists()


def test_publicar_dos_veces_no_sube_otra_vez(tmp_path, monkeypatch):
    video = _video(tmp_path)
    ajustes = SimpleNamespace(directos_skill_dir=tmp_path / "skill", video_largo_dir=tmp_path)
    destino = tmp_path / "publicados" / nombre_de(video)
    subidas = []

    def falso(skill, paso, *args, **kw):
        subidas.append(paso)
        (destino / "analisis").mkdir(parents=True)
        (destino / "analisis" / "estado.json").write_text(
            json.dumps({"publicado": {"url": "https://youtu.be/abc"}})
        )

    monkeypatch.setattr(proceso, "lanzar", falso)
    monkeypatch.setattr(proceso, "duracion", lambda ruta: 60.0)
    primero = proceso.publicar(ajustes, video, "T", None)
    segundo = proceso.publicar(ajustes, video, "T", None)  # el original ya se movió
    assert subidas == ["publicar"]
    assert segundo.url == primero.url


def test_el_resumen_de_cortes_avisa_de_lo_que_no_se_corto(tmp_path):
    f = tmp_path / "c.json"
    f.write_text(
        json.dumps(
            {
                "cortados": [{"desde": 10, "hasta": 25}],
                "omitidos": [{"desde": 600, "hasta": 780}],
            }
        )
    )
    texto = resumen_cortes(f)
    assert "1 tramos" in texto and "15 s" in texto
    assert "SIN cortar" in texto and "10:00–13:00" in texto
    assert resumen_cortes(tmp_path / "no.json") == ""
