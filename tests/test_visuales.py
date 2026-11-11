import re

import pytest

from fabrica.estaciones.carrusel import Carrusel, Diapositiva, Visual, revisar
from fabrica.produccion.carrusel_png import html_diapositiva, renderizar
from fabrica.produccion.visuales import html_visual, sin_marca, visual_de


def _diapositiva(**kw) -> Diapositiva:
    return Diapositiva(titulo="Dale una salida honesta", **kw)


@pytest.mark.parametrize(
    ("tipo", "lineas", "marca"),
    [
        ("codigo", ["# Reglas", "+ Dilo y para", "- No inventes"], 'class="ventana"'),
        ("chat", ["¿Funciona?", "Sí, todo."], 'class="burbuja yo"'),
        ("antes_despues", ["Haz que funcione", "Explica por qué"], "DESPUÉS"),
        ("cifra", ["1 regla", "evita que invente"], "1 regla</b>"),
        ("lista", ["Uno", "Dos"], 'class="visto"'),
        ("pasos", ["Uno", "Dos"], "<b>2</b>"),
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


def test_el_visual_va_en_las_diapositivas_interiores():
    d = _diapositiva(visual=Visual(tipo="chat", lineas=["Hola", "Buenas"]))
    assert 'id="visual"' in html_diapositiva(d, 2, 6)
    assert 'id="visual"' not in html_diapositiva(d, 1, 6)
    assert 'id="visual"' not in html_diapositiva(d, 6, 6)


def _reel(d: Diapositiva, tmp_path):
    """Renderiza `d` como diapositiva interior de un carrusel de tres."""
    ds = [Diapositiva(titulo="Portada"), d, Diapositiva(titulo="Súmate en codeia.dev")]
    return renderizar(Carrusel(diapositivas=ds, pie_de_post="p"), tmp_path)


def test_un_visual_que_no_cabe_se_simplifica_en_vez_de_tumbar_el_carrusel(tmp_path, caplog):
    largo = Visual(tipo="lista", lineas=["palabra " * 40] * 5)
    rutas = _reel(_diapositiva(visual=largo, puntos=["Uno", "Dos"]), tmp_path)
    assert len(rutas) == 3
    assert "no cabe, se simplifica" in caplog.text


PEOR_CASO = [
    Visual(tipo="codigo", etiqueta="e" * 24, lineas=["x" * 46] * 5),
    Visual(tipo="chat", lineas=["x" * 46] * 4),
    Visual(tipo="antes_despues", lineas=["x" * 46] * 2),
    Visual(tipo="cifra", lineas=["200.000 tk", "x" * 46]),
    Visual(tipo="lista", lineas=["x" * 46] * 5),
    Visual(tipo="pasos", lineas=["AGENTE: " + "x" * 38] * 5),
]


@pytest.mark.parametrize("visual", PEOR_CASO, ids=lambda v: v.tipo)
def test_el_peor_caso_valido_de_cada_tipo_cabe_sin_simplificarse(visual, tmp_path, caplog):
    assert revisar(_con(visual)) == []
    _reel(_diapositiva(visual=visual), tmp_path)
    assert "se simplifica" not in caplog.text


def test_las_variantes_van_de_la_mas_completa_al_solo_titular():
    from fabrica.produccion.carrusel_png import _variantes

    d = _diapositiva(visual=Visual(tipo="chat", lineas=["a", "b"]), puntos=["Uno"])
    completa, respaldo, titular = _variantes(d)
    assert completa.visual and respaldo.visual is None and respaldo.puntos == ["Uno"]
    assert titular.puntos == [] and titular.visual is None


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


def test_los_pasos_no_duplican_la_numeracion_y_separan_quien_lo_hace():
    html = html_visual(
        Visual(
            tipo="pasos", lineas=["1. Objetivo", "AGENTE: Redacta el correo", "Tres: sin número"]
        ),
        38,
    )
    assert "<b>1</b><div>Objetivo</div>" in html and "1. Objetivo" not in html
    assert "<small>AGENTE</small>Redacta el correo" in html
    assert "<div>Tres: sin número</div>" in html


def test_los_prefijos_que_anade_el_modelo_no_se_repiten_en_la_plantilla():
    lineas = ["TÚ: propón un plan", "AGENTE: estos ficheros", "TÚ: adelante", "Tú: gracias"]
    chat = html_visual(Visual(tipo="chat", lineas=lineas), 38)
    assert chat.count('class="burbuja yo"') == 3 and chat.count('class="burbuja ia"') == 1
    assert "TÚ:" not in chat and "AGENTE:" not in chat and ">adelante<" in chat
    par = html_visual(
        Visual(tipo="antes_despues", lineas=["MAL: cambia todo", "BIEN: limpia tres campos"]), 38
    )
    assert "MAL:" not in par and "BIEN:" not in par and ">limpia tres campos<" in par
    lista = html_visual(
        Visual(tipo="lista", lineas=["✓ Campos del formulario", "- Estado", "2026: año"]), 38
    )
    assert "✓" not in lista and "<div>Estado</div>" in lista and "<div>2026: año</div>" in lista


@pytest.mark.parametrize(
    "texto",
    [
        "2.000 euros al mes",
        "10.000 usuarios",
        "3-5 minutos",
        "-30 % de tiempo",
        "7-Zip",
        "1.",
        "*Campos* clave",
        "24:00 horas",
    ],
)
def test_las_cifras_y_los_nombres_no_se_confunden_con_una_marca(texto):
    assert sin_marca(texto) == texto


@pytest.mark.parametrize(
    ("texto", "limpio"),
    [
        ("1. Saca la lista", "Saca la lista"),
        ("2) Redacta", "Redacta"),
        ("- Estado", "Estado"),
        ("✓ Hecho", "Hecho"),
        ("• 3. Revisa", "Revisa"),
    ],
)
def test_la_marca_inicial_se_quita(texto, limpio):
    assert sin_marca(texto) == limpio


def test_en_el_chat_una_linea_sin_nombre_la_dice_el_otro():
    chat = html_visual(
        Visual(tipo="chat", lineas=["hola", "IA: dime", "IA: ¿sigues ahí?", "sí"]), 38
    )
    clases = re.findall(r'class="burbuja (yo|ia)"', chat)
    assert clases == ["yo", "ia", "ia", "yo"]
