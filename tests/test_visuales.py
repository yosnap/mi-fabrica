import pytest

from fabrica.estaciones.carrusel import Carrusel, Diapositiva, Visual, revisar
from fabrica.produccion import carrusel_png
from fabrica.produccion.carrusel_png import html_diapositiva, renderizar
from fabrica.produccion.visuales import html_visual, visual_de


def _diapositiva(**kw) -> Diapositiva:
    return Diapositiva(titulo="Dale una salida honesta", **kw)


@pytest.mark.parametrize(
    ("tipo", "lineas", "marca"),
    [
        ("codigo", ["# Reglas", "+ Dilo y para", "- No inventes"], 'class="ventana"'),
        ("chat", ["¿Funciona?", "Sí, todo."], 'class="burbuja yo"'),
        ("antes_despues", ["Haz que funcione", "Explica por qué"], "DESPUÉS"),
        ("cifra", ["1 regla", "evita que invente"], "<b>1 regla</b>"),
        ("lista", ["Uno", "Dos"], "<b>2.</b>"),
    ],
)
def test_cada_tipo_de_visual_se_dibuja(tipo, lineas, marca):
    assert marca in html_visual(Visual(tipo=tipo, lineas=lineas, etiqueta="CLAUDE.md"), 38)


def test_el_visual_escapa_todo_el_texto():
    v = Visual(tipo="codigo", etiqueta="<b>x</b>", lineas=["<script>alert(1)</script>"])
    html = html_visual(v, 38)
    assert "<script>" not in html and "&lt;script&gt;" in html and "&lt;b&gt;x" in html


def test_sin_visual_se_dibuja_una_lista_con_los_pasos_o_el_texto():
    assert visual_de(_diapositiva(puntos=["Uno", "Dos"])).lineas == ["Uno", "Dos"]
    assert visual_de(_diapositiva(texto="Apoyo")).lineas == ["Apoyo"]
    assert visual_de(_diapositiva()) is None
    propio = Visual(tipo="cifra", lineas=["3", "pasos"])
    assert visual_de(_diapositiva(puntos=["Uno"], visual=propio)) is propio


def test_el_reel_lleva_el_visual_y_el_carrusel_no():
    d = _diapositiva(visual=Visual(tipo="chat", lineas=["Hola", "Buenas"]))
    assert 'id="visual"' in html_diapositiva(d, 2, 6, para_reel=True)
    assert 'id="visual"' not in html_diapositiva(d, 2, 6)


def test_el_reel_no_lleva_foto_aunque_haya_catalogo(tmp_path, monkeypatch):
    def no_debe_llamarse(semilla):
        raise AssertionError("el reel no usa fotos")

    monkeypatch.setattr(carrusel_png, "_fotos", no_debe_llamarse)
    ds = [_diapositiva(visual=Visual(tipo="cifra", lineas=["1", "regla"])) for _ in range(2)]
    c = Carrusel(diapositivas=ds, pie_de_post="p")
    rutas = renderizar(c, tmp_path, para_reel=True)
    assert len(rutas) == 2 and rutas[0].stat().st_size > 5_000


def test_un_visual_que_no_cabe_falla_en_vez_de_cortarse(tmp_path):
    largo = Visual(tipo="lista", lineas=["palabra " * 20] * 5)
    c = Carrusel(diapositivas=[_diapositiva(visual=largo)], pie_de_post="p")
    with pytest.raises(RuntimeError, match="no cabe"):
        renderizar(c, tmp_path, para_reel=True)


def _con(visual: Visual) -> Carrusel:
    ds = [Diapositiva(titulo=f"Idea {i}", texto="Apoyo.") for i in range(5)]
    ds.append(Diapositiva(titulo="Súmate en codeia.dev", visual=visual))
    return Carrusel(diapositivas=ds, pie_de_post="p")


def test_revisar_acepta_un_visual_correcto():
    assert revisar(_con(Visual(tipo="antes_despues", lineas=["Mal", "Bien"]))) == []


@pytest.mark.parametrize(
    "visual",
    [
        Visual(tipo="lista", lineas=[]),
        Visual(tipo="lista", lineas=["x"] * 6),
        Visual(tipo="chat", lineas=["x" * 47]),
        Visual(tipo="codigo", etiqueta="e" * 25, lineas=["x"]),
        Visual(tipo="antes_despues", lineas=["solo una"]),
        Visual(tipo="cifra", lineas=["solo el dato"]),
    ],
)
def test_revisar_rechaza_un_visual_fuera_de_las_reglas(visual):
    assert len(revisar(_con(visual))) == 1
