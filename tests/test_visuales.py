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
        ("cifra", ["1 regla", "evita que invente"], "1 regla</b>"),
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


def test_el_visual_va_en_el_carrusel_y_en_el_reel_y_la_foto_solo_si_se_pide():
    d = _diapositiva(visual=Visual(tipo="chat", lineas=["Hola", "Buenas"]))
    assert 'id="visual"' in html_diapositiva(d, 2, 6)
    assert 'id="visual"' in html_diapositiva(d, 2, 6, para_reel=True)
    assert 'id="visual"' not in html_diapositiva(d, 2, 6, con_foto=True)


def test_sin_con_foto_no_se_usan_fotos_aunque_haya_catalogo(tmp_path, monkeypatch):
    def no_debe_llamarse(semilla):
        raise AssertionError("por defecto no se usan fotos")

    monkeypatch.setattr(carrusel_png, "_fotos", no_debe_llamarse)
    ds = [_diapositiva(visual=Visual(tipo="cifra", lineas=["1", "regla"])) for _ in range(2)]
    c = Carrusel(diapositivas=ds, pie_de_post="p")
    rutas = renderizar(c, tmp_path)
    assert len(rutas) == 2 and rutas[0].stat().st_size > 5_000


def _reel(d: Diapositiva, tmp_path):
    """Renderiza `d` como diapositiva interior de un reel de tres."""
    ds = [Diapositiva(titulo="Portada"), d, Diapositiva(titulo="Súmate en codeia.dev")]
    return renderizar(Carrusel(diapositivas=ds, pie_de_post="p"), tmp_path, para_reel=True)


def test_un_visual_que_no_cabe_se_simplifica_en_vez_de_tumbar_el_reel(tmp_path, caplog):
    largo = Visual(tipo="lista", lineas=["palabra " * 20] * 5)
    rutas = _reel(_diapositiva(visual=largo, puntos=["Uno", "Dos"]), tmp_path)
    assert len(rutas) == 3
    assert "no cabe, se simplifica" in caplog.text


PEOR_CASO = [
    Visual(tipo="codigo", etiqueta="e" * 24, lineas=["x" * 46] * 5),
    Visual(tipo="chat", lineas=["x" * 46] * 4),
    Visual(tipo="antes_despues", lineas=["x" * 46] * 2),
    Visual(tipo="cifra", lineas=["200.000 tk", "x" * 46]),
    Visual(tipo="lista", lineas=["x" * 46] * 5),
]


@pytest.mark.parametrize("visual", PEOR_CASO, ids=lambda v: v.tipo)
def test_el_peor_caso_valido_de_cada_tipo_cabe_sin_simplificarse(visual, tmp_path, caplog):
    assert revisar(_con(visual)) == []
    _reel(_diapositiva(visual=visual), tmp_path)
    assert "se simplifica" not in caplog.text


def test_el_visual_no_pisa_los_subtitulos_del_reel():
    from fabrica.produccion.reel_ass import MARGEN_SUBTITULOS, TAMANO_LETRA
    from fabrica.produccion.reel_mp4 import DIAPOSITIVA_Y
    from fabrica.produccion.visuales import VISUAL_ALTO, VISUAL_TOP
    from fabrica.produccion.zona_segura import ALTO

    arriba_subtitulos = ALTO - MARGEN_SUBTITULOS - 2 * TAMANO_LETRA * 1.25 - DIAPOSITIVA_Y
    assert VISUAL_TOP + VISUAL_ALTO <= arriba_subtitulos


def test_la_portada_y_el_cierre_ignoran_el_visual_del_modelo():
    from fabrica.produccion.carrusel_png import _variantes

    d = _diapositiva(visual=Visual(tipo="chat", lineas=["a", "b"]))
    assert all(v.visual is None for v in _variantes(d, 1, 6))
    assert all(v.visual is None for v in _variantes(d, 6, 6))
    assert _variantes(d, 3, 6)[0].visual is not None
    assert _variantes(d, 3, 6, True) == [d]


def test_un_visual_invalido_se_quita_en_vez_de_tumbar_el_carrusel():
    from fabrica.estaciones.carrusel import _sin_visuales_invalidos

    c = _con(Visual(tipo="chat", lineas=["x"] * 6))
    assert revisar(c) and revisar(_sin_visuales_invalidos(c)) == []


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
        Visual(tipo="cifra", lineas=["200.000 tokens", "significa"]),
        Visual(tipo="chat", lineas=["x"] * 5),
        Visual(tipo="antes_despues", lineas=["a", "b", "c"]),
        Visual(tipo="cifra", lineas=["1", "a", "b"]),
    ],
)
def test_revisar_rechaza_un_visual_fuera_de_las_reglas(visual):
    assert len(revisar(_con(visual))) == 1


def test_la_lista_no_duplica_la_numeracion_que_ya_trae_el_modelo():
    html = html_visual(
        Visual(tipo="lista", lineas=["1. Objetivo", "2) Stack", "Tres: sin número"]), 38
    )
    assert "<b>1.</b><span>Objetivo</span>" in html and "<span>Stack</span>" in html
    assert "<span>Tres: sin número</span>" in html and "1. Objetivo" not in html
