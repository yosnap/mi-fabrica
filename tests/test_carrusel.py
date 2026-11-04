from fabrica.estaciones.carrusel import Carrusel, Diapositiva, redactar_carrusel, revisar
from fabrica.produccion.carrusel_png import html_diapositiva, renderizar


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
    assert "&lt;script&gt;" in html_diapositiva("<script>", "x", 1, 6, 48)


def test_renderiza_png_con_las_dimensiones_de_marca(tmp_path):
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
    normal = html_diapositiva("Idea", "texto", 3, 9, 48)
    assert "03/09" in normal and "Desliza" in normal
    reel = html_diapositiva("Idea", "texto", 3, 9, 48, para_reel=True)
    assert "03/09" not in reel and "Desliza" not in reel and "Idea" in reel
