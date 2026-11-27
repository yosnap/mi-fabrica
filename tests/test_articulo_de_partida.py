"""El artículo de partida: ficha, ángulo, hechos, textos de redes y textos del reel."""

import pytest

from fabrica.calidad.hechos import del_articulo
from fabrica.estaciones.articulo import bloque_articulo
from fabrica.estaciones.textos_redes import LIMITES, TextosRedes, _con_enlace, revisar
from fabrica.ideas.angulo import desde_idea
from fabrica.ideas.repositorio import IdeaGuardada
from fabrica.perfiles import ficha
from fabrica.publicacion.reel import textos_reel

URL = "https://sitio.test/blog/worktrees"


@pytest.fixture
def perfil(tmp_path, monkeypatch):
    monkeypatch.setenv("FABRICA_PERFILES_DIR", str(tmp_path))
    monkeypatch.setenv("FABRICA_PERFIL", "prueba")
    (tmp_path / "prueba").mkdir()

    def escribir(extra: str):
        (tmp_path / "prueba" / "perfil.toml").write_text(
            f'nombre = "P"\nhermes = "prueba"\nnicho = "n"\nperfil = "t"\n{extra}'
        )

    return escribir


def test_la_web_del_perfil_se_lee_y_se_limpia(perfil):
    perfil('web = " https://sitio.test/ "\n')
    assert ficha.cargar().web == "https://sitio.test"


def test_sin_web_la_ficha_la_deja_vacia(perfil):
    perfil("")
    assert ficha.cargar().web == ""


@pytest.mark.parametrize("web", ['"ftp://x.test"', '"sitio.test"', "5"])
def test_una_web_invalida_se_rechaza(perfil, web):
    perfil(f"web = {web}\n")
    with pytest.raises(ficha.FichaInvalida):
        ficha.cargar()


def test_el_angulo_lleva_el_articulo_y_lo_cita_primero():
    idea = IdeaGuardada(
        1, "T", "g", "p", "e", "Tema", 8, [], "guardada", None, URL, "Worktrees", "Texto"
    )
    a = desde_idea(idea, [])
    assert a["articulo"] == {"url": URL, "titulo": "Worktrees", "texto": "Texto"}
    assert a["fuentes"][0] == URL
    assert any("Artículo de partida" in e and URL in e for e in a["evidencia"])


def test_un_angulo_sin_articulo_no_lo_inventa():
    a = desde_idea(IdeaGuardada(1, "T", "g", "p", "e", "Tema", 8, [], "guardada"), [])
    assert not a.get("articulo") and URL not in a["fuentes"]


def test_bloque_articulo_vacio_sin_articulo():
    assert bloque_articulo(None) == ""
    assert "Worktrees" in bloque_articulo({"url": URL, "titulo": "Worktrees", "texto": "Cuerpo"})


def test_del_articulo_devuelve_solo_las_frases_en_primera_persona():
    frases = del_articulo("Un worktree es una carpeta. Lo hemos probado en producción. Es útil.")
    assert frases == ["Lo hemos probado en producción."]


def _textos(largo: int = 10) -> TextosRedes:
    return TextosRedes(
        instagram="a " * largo + "#x #y #z #w #v",
        facebook="b " * largo,
        linkedin="c " * largo,
        x="d " * largo,
    )


def test_con_enlace_lo_pone_en_las_cuatro_redes_y_respeta_los_limites():
    t = _con_enlace(_textos(2000), URL)
    for red, limite in LIMITES.items():
        texto = getattr(t, red)
        assert texto.endswith(URL) and len(texto) <= limite
    assert len(t.x) <= 270


def test_con_enlace_no_lo_duplica_ni_cambia_nada_sin_enlace():
    t = _con_enlace(_textos(), URL)
    assert _con_enlace(t, URL).x.count(URL) == 1
    assert _con_enlace(_textos(), None) == _textos()


def test_revisar_exige_el_enlace_cuando_hay_articulo():
    assert any("enlace" in p.lower() for p in revisar(_textos(), URL))
    assert not any("enlace" in p.lower() for p in revisar(_con_enlace(_textos(), URL), URL))


def test_textos_del_reel_con_y_sin_enlace():
    con = textos_reel("Título", ["instagram", "x"], URL)
    assert set(con) == {"instagram", "x"} and URL in con["x"] and con["x"].startswith("Título")
    assert URL not in textos_reel("Título", ["x"])["x"]


def test_un_enlace_demasiado_largo_para_x_falla_con_un_mensaje_claro():
    largo = "https://sitio.test/blog/" + "a" * 260
    with pytest.raises(ValueError, match="URL más corta"):
        _con_enlace(_textos(), largo)


def test_con_enlace_no_revienta_si_el_texto_recortado_es_una_sola_palabra():
    t = TextosRedes(instagram="i", facebook="f", linkedin="l", x="x" * 400)
    assert _con_enlace(t, URL).x.endswith(URL) and len(_con_enlace(t, URL).x) <= 270
