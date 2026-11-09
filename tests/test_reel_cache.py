"""El reel reutiliza la voz y los tiempos ya generados para no gastar créditos al rehacer el montaje."""

from types import SimpleNamespace

import pytest

from fabrica.estaciones.reel import TextoReel
from fabrica.produccion import reel as modulo
from fabrica.voz.elevenlabs import Palabra, Voz


@pytest.fixture
def entorno(tmp_path, monkeypatch):
    (tmp_path / "r1").mkdir()
    diapo = tmp_path / "r1" / "slide.png"
    diapo.write_bytes(b"png")
    llamadas = {"voz": 0, "texto": 0}

    def sintetizar(texto, ajustes):
        llamadas["voz"] += 1
        return Voz(b"mp3", [Palabra("hola", 0.0, 0.5), Palabra("mundo", 0.5, 1.0)], len(texto))

    def redactar(llm, modelo, guion, descripciones, **kw):
        llamadas["texto"] += 1
        return TextoReel(titulo="¿Qué es un worktree?", diapositivas=[1], fragmentos=["hola mundo"])

    ajustes = SimpleNamespace(artefactos_dir=tmp_path)
    monkeypatch.setattr(modulo, "cargar", lambda: ajustes)
    monkeypatch.setattr(modulo, "modelo_para", lambda *a, **k: "m")
    monkeypatch.setattr(modulo, "crear_cliente", lambda a=None: ("x", object()))
    monkeypatch.setattr(modulo, "redactar_reel", redactar)
    monkeypatch.setattr(modulo, "sintetizar", sintetizar)
    monkeypatch.setattr(modulo, "duracion_de", lambda ruta: 1.0)
    monkeypatch.setattr(modulo, "montar", lambda *a: SimpleNamespace(duracion=1.5, avisos=[]))
    monkeypatch.setattr(modulo, "sha256", lambda ruta: "h")
    monkeypatch.setattr(modulo.repo, "artefactos_de", lambda run_id, tipo: [("r1/slide.png", {})])
    monkeypatch.setattr(modulo.repo, "teleprompter_final", lambda run_id: "guion")
    monkeypatch.setattr(modulo.repo, "borrar_artefactos", lambda *a: None)
    monkeypatch.setattr(modulo.repo, "registrar_artefacto", lambda *a: None)

    def montar_y_crear(rutas, tramos, audio, ass, mp4):
        mp4.write_bytes(b"mp4")
        return SimpleNamespace(duracion=1.5, avisos=[])

    monkeypatch.setattr(modulo, "montar", montar_y_crear)
    return llamadas


def test_rehacer_el_reel_no_vuelve_a_gastar_voz(entorno):
    primero = modulo.producir_reel("r1")
    segundo = modulo.producir_reel("r1")
    assert entorno == {"voz": 1, "texto": 1}
    assert primero.caracteres_voz > 0 and segundo.caracteres_voz == 0


def test_pedir_voz_nueva_vuelve_a_generarla(entorno):
    modulo.producir_reel("r1")
    modulo.producir_reel("r1", nueva_voz=True)
    assert entorno == {"voz": 2, "texto": 2}


def test_usa_las_diapositivas_sin_interfaz_si_existen(entorno, monkeypatch):
    montadas = []
    monkeypatch.setattr(
        modulo.repo,
        "artefactos_de",
        lambda run_id, tipo: [(f"r1/{tipo}.png", {})] if tipo == "carrusel_reel" else [],
    )
    (modulo.cargar().artefactos_dir / "r1" / "carrusel_reel.png").write_bytes(b"png")

    def montar(rutas, tramos, audio, ass, mp4):
        montadas.append([r.name for r in rutas])
        mp4.write_bytes(b"mp4")
        return SimpleNamespace(duracion=1.5, avisos=[])

    monkeypatch.setattr(modulo, "montar", montar)
    modulo.producir_reel("r1")
    assert montadas == [["carrusel_reel.png"]]


def test_solo_monta_las_diapositivas_elegidas(entorno, monkeypatch):
    montadas = []
    carpeta = modulo.cargar().artefactos_dir / "r1"
    for n in (1, 2, 3):
        (carpeta / f"s{n}.png").write_bytes(b"png")
    monkeypatch.setattr(
        modulo.repo, "artefactos_de", lambda run_id, tipo: [(f"r1/s{n}.png", {}) for n in (1, 2, 3)]
    )
    monkeypatch.setattr(
        modulo,
        "redactar_reel",
        lambda *a, **kw: TextoReel(
            titulo="¿Qué es un worktree?", diapositivas=[3], fragmentos=["hola mundo"]
        ),
    )

    def montar(rutas, tramos, audio, ass, mp4):
        montadas.append([r.name for r in rutas])
        mp4.write_bytes(b"mp4")
        return SimpleNamespace(duracion=1.5, avisos=[])

    monkeypatch.setattr(modulo, "montar", montar)
    modulo.producir_reel("r1")
    assert montadas == [["s3.png"]]
