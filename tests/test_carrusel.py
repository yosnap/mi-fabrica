import json

import pytest
from PIL import Image

from fabrica.estaciones.carrusel import Carrusel, Diapositiva, redactar_carrusel, revisar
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
    assert (
        len(problemas) == 5
    )  # nº de diapositivas, título, texto, apoyo de portada, sin codeia.dev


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


def test_html_lleva_contador_y_pista_salvo_la_ultima_que_invita_a_la_comunidad():
    d = Diapositiva(titulo="Idea", texto="texto")
    normal = html_diapositiva(d, 3, 9)
    assert "03/09" in normal and "Desliza" in normal
    ultima = html_diapositiva(Diapositiva(titulo="Súmate"), 9, 9)
    assert "Desliza" not in ultima and 'class="url">codeia.dev' in ultima and "Discord" in ultima


def test_la_portada_lleva_el_titular_grande_y_la_frase_de_apoyo_sin_visual():
    d = Diapositiva(
        titulo="Gasta menos", acento="en cada mensaje", texto="Tres ajustes que lo cambian."
    )
    portada, interior = html_diapositiva(d, 1, 6), html_diapositiva(d, 2, 6)
    assert 'class="apoyo"' in portada and 'id="visual"' not in portada
    assert 'id="visual"' in interior and 'class="apoyo"' not in interior


def test_los_puntos_salen_numerados_y_con_acento_en_el_titular():
    d = Diapositiva(
        antetitulo="que no se acabe",
        titulo="Gasta menos",
        acento="en cada mensaje",
        puntos=["Uno", "Dos"],
    )
    html = html_diapositiva(d, 2, 6)
    assert "QUE NO SE ACABE" in html and "en cada mensaje" in html
    assert "<b>1</b>" in html and "<b>2</b>" in html


def test_revisar_limita_los_puntos():
    c = _carrusel()
    c.diapositivas[1] = Diapositiva(titulo="t", puntos=["a", "b", "c", "d"])
    assert any("puntos" in p for p in revisar(c))


def test_el_resumen_une_titular_puntos_y_texto():
    d = Diapositiva(titulo="Gasta menos", acento="en cada mensaje", puntos=["Uno", "Dos"])
    assert d.resumen() == "Gasta menos en cada mensaje. Uno. Dos"


def test_renderiza_sin_fotos_y_en_claro(tmp_path):
    rutas = renderizar(_carrusel(3), tmp_path)
    assert len(rutas) == 3 and rutas[0].stat().st_size > 5_000
    r, g, b = Image.open(rutas[1]).convert("RGB").getpixel((540, 1300))
    assert min(r, g, b) > 200  # fondo claro


def test_html_escapa_antetitulo_acento_y_puntos():
    d = Diapositiva(antetitulo="<i>a</i>", titulo="t", acento="<b>x</b>", puntos=["<u>p</u>"])
    html = html_diapositiva(d, 2, 6)
    assert "<i>a" not in html and "<b>x" not in html and "<u>p" not in html
    assert "&lt;u&gt;p&lt;/u&gt;" in html


def test_un_titular_que_no_cabe_falla_en_vez_de_cortarse(tmp_path):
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


def test_una_palabra_larguisima_no_se_sale_por_los_lados(tmp_path):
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


def test_sin_visual_se_dibujan_los_pasos_de_la_diapositiva():
    d = Diapositiva(antetitulo="El error", titulo="Gasta menos", puntos=["Uno", "Dos"])
    html = html_diapositiva(d, 2, 6)
    assert 'id="visual"' in html and 'class="paso"' in html
    assert "Gasta menos" in html and "EL ERROR" in html


def test_revisar_limita_la_frase_de_apoyo_de_la_portada():
    c = _carrusel()
    c.diapositivas[0] = Diapositiva(titulo="Gancho", texto="x" * 120)
    assert any("Portada" in p for p in revisar(c))


def test_la_monotonia_pide_variar_las_plantillas_y_provoca_un_reintento_sin_tumbar_el_carrusel():
    from fabrica.estaciones.carrusel import Visual, monotonia

    def con(tipos):
        c = _carrusel(len(tipos) + 2)
        for i, t in enumerate(tipos, 1):
            c.diapositivas[i] = Diapositiva(
                titulo=f"Idea {i}", visual=Visual(tipo=t, lineas=["a", "b"])
            )
        return c

    assert monotonia(con(["lista", "lista", "pasos", "chat"])) == []
    repetido = con(["lista", "lista", "lista", "chat"])
    assert "«lista» se repite en 3" in monotonia(repetido)[0]

    class LLM:
        def __init__(self):
            self.prompts = []

        def estructurado(self, prompt, esquema, modelo, max_tokens=2048):
            self.prompts.append(prompt)
            return repetido

    llm = LLM()
    assert redactar_carrusel(llm, "m", "guion") == repetido  # se reintenta, pero no falla
    assert len(llm.prompts) == 2 and "varía los tipos" in llm.prompts[1]


def test_si_el_reintento_por_monotonia_sale_peor_se_conserva_el_primero():
    from fabrica.estaciones.carrusel import Visual

    monotono = _carrusel(6)
    for i in range(1, 5):
        monotono.diapositivas[i] = Diapositiva(
            titulo=f"Idea {i}", visual=Visual(tipo="lista", lineas=["a", "b"])
        )
    peor = _carrusel(6)
    peor.diapositivas[2] = Diapositiva(titulo="t" * 200)
    respuestas = [monotono, peor]

    class LLM:
        def estructurado(self, prompt, esquema, modelo, max_tokens=2048):
            return respuestas.pop(0)

    assert redactar_carrusel(LLM(), "m", "guion") == monotono


def test_la_monotonia_cuenta_lo_que_se_pinta_y_solo_en_las_interiores():
    from fabrica.estaciones.carrusel import Visual, monotonia

    c = _carrusel(6)
    for i in range(1, 4):  # sin visual del modelo: se pintan sus pasos de respaldo
        c.diapositivas[i] = Diapositiva(titulo=f"Idea {i}", puntos=["Uno", "Dos"])
    assert "«pasos» se repite en 3" in monotonia(c)[0]
    c = _carrusel(6)
    lista = Visual(tipo="lista", lineas=["a"])
    c.diapositivas[0] = Diapositiva(titulo="Portada", visual=lista)  # la portada no lo pinta
    c.diapositivas[1] = Diapositiva(titulo="Idea", visual=lista)
    c.diapositivas[2] = Diapositiva(titulo="Idea", visual=lista)
    c.diapositivas[3] = Diapositiva(titulo="Idea", visual=Visual(tipo="chat", lineas=["a", "b"]))
    c.diapositivas[4] = Diapositiva(titulo="Solo titular")
    assert monotonia(c) == []


def _largo(n: int) -> str:
    return ("palabra " * 40)[:n].strip()


def test_tras_el_reintento_un_texto_algo_largo_no_tumba_el_carrusel_y_se_pinta_entero(tmp_path):
    from fabrica.calidad.exigencia import ErrorCalidad
    from fabrica.estaciones.carrusel import HOLGURA, TITULO_MAX
    from fabrica.produccion import carrusel_png

    def con_apoyo(largo: int, titulo: int = TITULO_MAX) -> Carrusel:
        c = _carrusel()
        c.diapositivas[0] = Diapositiva(
            titulo=_largo(titulo), acento=_largo(32), texto=_largo(largo)
        )
        c.diapositivas[1] = Diapositiva(titulo="Pasos", puntos=[_largo(121)] * 3)
        return c

    class LLM:
        def __init__(self, *respuestas: Carrusel) -> None:
            self.respuestas = list(respuestas)

        def estructurado(self, prompt, esquema, modelo, max_tokens=2048):
            return self.respuestas.pop(0)

    assert revisar(con_apoyo(121)) and revisar(con_apoyo(121), HOLGURA) == []
    c = redactar_carrusel(LLM(con_apoyo(121), con_apoyo(121)), "m", "guion")
    assert len(renderizar(c, tmp_path)) == 6
    # Se pinta entero: la portada conserva la frase de apoyo y los pasos siguen ahí.
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        page = p.chromium.launch().new_page(viewport={"width": 1080, "height": 1350})
        assert carrusel_png._ajustar(page, c.diapositivas[0], 1, 6)
        assert carrusel_png._ajustar(page, c.diapositivas[1], 2, 6)
    with pytest.raises(ErrorCalidad, match="Portada"):
        redactar_carrusel(LLM(con_apoyo(200), con_apoyo(200)), "m", "guion")
    # La holgura no vale para el titular ni para la cantidad de pasos.
    assert revisar(con_apoyo(60, titulo=TITULO_MAX + 5), HOLGURA)
    muchos = _carrusel()
    muchos.diapositivas[1] = Diapositiva(titulo="Pasos", puntos=["a", "b", "c", "d"])
    assert revisar(muchos, HOLGURA)
    # Si el primero solo era algo largo y el reintento sale peor, vale el primero.
    c = redactar_carrusel(LLM(con_apoyo(121), _carrusel(1)), "m", "guion")
    assert len(c.diapositivas) == 6


def test_el_carrusel_que_nombra_los_mods_se_reintenta_y_no_pasa():
    from fabrica.calidad.exigencia import ErrorCalidad

    con_mods = _carrusel()
    con_mods.diapositivas[1] = Diapositiva(titulo="Usa los mods", texto="Apoyo breve.")

    class LLM:
        def __init__(self):
            self.prompts = []

        def estructurado(self, prompt, esquema, modelo, max_tokens=2048):
            self.prompts.append(prompt)
            return con_mods

    llm = LLM()
    with pytest.raises(ErrorCalidad, match="Claude Mods"):
        redactar_carrusel(llm, "m", "guion")
    assert len(llm.prompts) == 2 and "Claude Mods" in llm.prompts[1]
