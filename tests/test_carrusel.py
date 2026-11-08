import json

import pytest
from PIL import Image

from fabrica.estaciones.carrusel import Carrusel, Diapositiva, redactar_carrusel, revisar
from fabrica.produccion import carrusel_png
from fabrica.produccion.carrusel_png import html_diapositiva, renderizar
from fabrica.produccion.fotos import elegir


def _carrusel(n: int = 6, ultima: str = "Súmate en codeia.dev") -> Carrusel:
    ds = [Diapositiva(titulo=f"Idea {i}", texto="Apoyo breve.") for i in range(n - 1)]
    ds.append(Diapositiva(titulo=ultima, texto=""))
    return Carrusel(diapositivas=ds, pie_de_post="pie")


def test_revisar_acepta_un_carrusel_correcto():
    assert revisar(_carrusel()) == []


def test_revisar_detecta_exceso_de_texto_pocas_diapositivas_y_falta_de_cta():
    c = _carrusel(3, ultima="Gracias")
    c.diapositivas[0] = Diapositiva(titulo="t" * 80, texto="x" * 200)
    problemas = revisar(c)
    assert len(problemas) == 4  # nº de diapositivas, título, texto, sin codeia.dev


def test_redactar_reintenta_una_vez_con_los_motivos():
    class LLM:
        def __init__(self):
            self.prompts, self.respuestas = [], [_carrusel(3), _carrusel(6)]

        def estructurado(self, prompt, esquema, modelo, max_tokens=2048):
            self.prompts.append(prompt)
            return self.respuestas.pop(0)

    llm = LLM()
    c = redactar_carrusel(llm, "m", "guion")
    assert len(c.diapositivas) == 6 and len(llm.prompts) == 2
    assert "entre 6 y 9" in llm.prompts[1]


def test_html_escapa_el_texto():
    assert "&lt;script&gt;" in html_diapositiva(Diapositiva(titulo="<script>"), 1, 6)


def test_renderiza_png_con_las_dimensiones_de_marca(tmp_path, monkeypatch):
    monkeypatch.setattr(carrusel_png, "_fotos", lambda semilla: (None, None))
    rutas = renderizar(_carrusel(), tmp_path)
    assert len(rutas) == 6 and rutas[0].name == "slide-01.png"
    assert rutas[0].read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
    assert rutas[0].stat().st_size > 5_000


def test_si_sigue_incumpliendo_tras_el_reintento_falla_con_los_motivos():
    import pytest

    from fabrica.calidad.exigencia import ErrorCalidad

    class LLM:
        def estructurado(self, prompt, esquema, modelo, max_tokens=2048):
            return _carrusel(1)

    with pytest.raises(ErrorCalidad, match="entre 6 y 9"):
        redactar_carrusel(LLM(), "m", "guion")


def test_si_sobran_diapositivas_tras_el_reintento_se_conservan_el_gancho_y_el_cierre():
    class LLM:
        def estructurado(self, prompt, esquema, modelo, max_tokens=2048):
            return _carrusel(12)

    c = redactar_carrusel(LLM(), "m", "guion")
    assert len(c.diapositivas) == 9
    assert c.diapositivas[0].titulo == "Idea 0" and "codeia.dev" in c.diapositivas[-1].titulo


def test_html_para_reel_no_lleva_contador_ni_pista():
    d = Diapositiva(titulo="Idea", texto="texto")
    normal = html_diapositiva(d, 3, 9)
    assert "03/09" in normal and "Desliza" in normal
    reel = html_diapositiva(d, 3, 9, para_reel=True)
    assert "03/09" not in reel and "Desliza" not in reel and "Idea" in reel


def test_los_puntos_salen_numerados_y_con_acento_en_el_titular():
    d = Diapositiva(
        antetitulo="que no se acabe",
        titulo="Gasta menos",
        acento="en cada mensaje",
        puntos=["Uno", "Dos"],
    )
    html = html_diapositiva(d, 2, 6)
    assert "QUE NO SE ACABE" in html and "en cada mensaje" in html
    assert "<b>1.</b>" in html and "<b>2.</b>" in html


def test_revisar_limita_los_puntos():
    c = _carrusel()
    c.diapositivas[1] = Diapositiva(titulo="t", puntos=["a", "b", "c", "d"])
    assert any("puntos" in p for p in revisar(c))


def test_el_resumen_une_titular_puntos_y_texto():
    d = Diapositiva(titulo="Gasta menos", acento="en cada mensaje", puntos=["Uno", "Dos"])
    assert d.resumen() == "Gasta menos en cada mensaje. Uno. Dos"


@pytest.mark.parametrize(
    "error",
    [
        RuntimeError("sin catálogo"),
        KeyError("expresion"),
        ValueError("json roto"),
        ModuleNotFoundError("rembg"),
    ],
)
def test_sin_fotos_el_carrusel_se_renderiza_igualmente(tmp_path, monkeypatch, error):
    def falla(*a, **k):
        raise error

    monkeypatch.setattr(carrusel_png, "foto_para", falla)
    assert carrusel_png._fotos("x") == (None, None)
    rutas = renderizar(_carrusel(3), tmp_path, semilla="x")
    assert len(rutas) == 3 and rutas[0].stat().st_size > 5_000


def test_renderiza_con_una_foto_recortada(tmp_path, monkeypatch):
    foto = tmp_path / "figura.png"
    Image.new("RGBA", (400, 900), (200, 120, 90, 255)).save(foto)
    sin = tmp_path / "sin"
    monkeypatch.setattr(carrusel_png, "_fotos", lambda semilla: (None, None))
    rutas_sin = renderizar(_carrusel(3), sin)
    monkeypatch.setattr(carrusel_png, "_fotos", lambda semilla: (foto, foto))
    rutas = renderizar(_carrusel(3), tmp_path / "con")
    assert rutas[0].read_bytes() != rutas_sin[0].read_bytes()  # la foto se ve en la imagen


def test_html_escapa_antetitulo_acento_y_puntos():
    d = Diapositiva(antetitulo="<i>a</i>", titulo="t", acento="<b>x</b>", puntos=["<u>p</u>"])
    html = html_diapositiva(d, 2, 6)
    assert "<i>a" not in html and "<b>x" not in html and "<u>p" not in html
    assert "&lt;u&gt;p&lt;/u&gt;" in html


def test_un_titular_que_no_cabe_falla_en_vez_de_cortarse(tmp_path, monkeypatch):
    monkeypatch.setattr(carrusel_png, "_fotos", lambda semilla: (None, None))
    c = Carrusel(
        diapositivas=[
            Diapositiva(titulo="palabra " * 60),
            Diapositiva(titulo="b"),
            Diapositiva(titulo="c"),
        ],
        pie_de_post="pie",
    )
    with pytest.raises(RuntimeError, match="no cabe"):
        renderizar(c, tmp_path)


def test_una_palabra_larguisima_no_se_sale_por_los_lados(tmp_path, monkeypatch):
    monkeypatch.setattr(carrusel_png, "_fotos", lambda semilla: (None, None))
    c = Carrusel(
        diapositivas=[
            Diapositiva(titulo="Antiinflamatoriamente" * 2),
            Diapositiva(titulo="b"),
            Diapositiva(titulo="c"),
        ],
        pie_de_post="pie",
    )
    assert len(renderizar(c, tmp_path)) == 3  # parte la palabra en vez de cortarla


def test_revisar_rechaza_puntos_y_texto_a_la_vez_y_puntos_largos():
    c = _carrusel()
    c.diapositivas[1] = Diapositiva(titulo="t", puntos=["a"], texto="se perdería")
    assert any("no los dos" in p for p in revisar(c))
    c.diapositivas[1] = Diapositiva(titulo="t", puntos=["x" * 200])
    assert any("puntos de" in p for p in revisar(c))


def test_el_catalogo_puede_excluir_una_foto_de_un_uso(tmp_path):
    fotos = [
        {"archivo": "a.png", "expresion": "serio", "usar": True, "excluir_de": ["carrusel"]},
        {"archivo": "b.png", "expresion": "serio", "usar": True},
    ]
    (tmp_path / "catalogo.json").write_text(json.dumps({"fotos": fotos}))
    assert {elegir("serio", str(i), tmp_path, "carrusel")["archivo"] for i in range(20)} == {
        "b.png"
    }
    assert {elegir("serio", str(i), tmp_path)["archivo"] for i in range(20)} == {"a.png", "b.png"}


def test_excluir_de_escrito_como_cadena_no_rompe_la_eleccion(tmp_path):
    fotos = [
        {"archivo": "a.png", "expresion": "serio", "usar": True, "excluir_de": "carrusel"},
        {"archivo": "b.png", "expresion": "serio", "usar": True},
    ]
    (tmp_path / "catalogo.json").write_text(json.dumps({"fotos": fotos}))
    assert {elegir("serio", str(i), tmp_path, "carrusel")["archivo"] for i in range(20)} == {
        "b.png"
    }
    assert {elegir("serio", str(i), tmp_path)["archivo"] for i in range(20)} == {"a.png", "b.png"}


def test_el_reel_no_dibuja_el_panel_de_pasos_porque_ahi_van_los_subtitulos():
    d = Diapositiva(antetitulo="El error", titulo="Gasta menos", puntos=["Uno", "Dos"])
    normal = html_diapositiva(d, 2, 6)
    reel = html_diapositiva(d, 2, 6, para_reel=True)
    assert 'id="panel"' in normal and "<b>1.</b>" in normal
    assert 'id="panel"' not in reel and "<b>1.</b>" not in reel
    assert "Gasta menos" in reel and "EL ERROR" in reel  # el titular sí se queda
    assert carrusel_png._alturas_foto(d, True) == carrusel_png._alturas_foto(
        Diapositiva(titulo="t"), True
    )  # sin panel la figura puede ser más grande
