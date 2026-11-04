import json

from PIL import Image

from fabrica.estaciones.miniatura import Miniaturas, Variante, redactar_miniaturas, revisar
from fabrica.produccion import fotos
from fabrica.produccion.miniatura_png import ESTILOS, renderizar, version_320

EXPRESIONES = ["sorpresa", "serio"]


def _v(texto="El test que mintió", resaltar="mintió", expresion="sorpresa") -> Variante:
    return Variante(texto=texto, resaltar=resaltar, expresion=expresion)


def test_revisar_acepta_dos_variantes_distintas():
    assert (
        revisar(Miniaturas(a=_v(), b=_v("Revisa tu agente", "Revisa", "serio")), EXPRESIONES) == []
    )


def test_revisar_detecta_texto_largo_resaltado_ausente_expresion_inventada_y_duplicado():
    m = Miniaturas(
        a=_v("una frase demasiado larga para una miniatura", "nada", "triste"),
        b=_v("una frase demasiado larga para una miniatura", "nada", "triste"),
    )
    problemas = revisar(m, EXPRESIONES)
    assert any("máximo" in p for p in problemas)
    assert any("resaltar" in p for p in problemas)
    assert any("expresión" in p for p in problemas)
    assert any("distintas" in p for p in problemas)


def test_redactar_reintenta_una_vez():
    class LLM:
        def __init__(self):
            malo = Miniaturas(a=_v("x " * 9, "x", "serio"), b=_v("y", "y", "serio"))
            bueno = Miniaturas(a=_v(), b=_v("Revisa tu agente", "Revisa", "serio"))
            self.respuestas, self.n = [malo, bueno], 0

        def estructurado(self, prompt, esquema, modelo, max_tokens=2048):
            self.n += 1
            return self.respuestas.pop(0)

    llm = LLM()
    m = redactar_miniaturas(llm, "m", "titulo", "guion", EXPRESIONES)
    assert llm.n == 2 and m.a.texto == "El test que mintió"


def _carpeta_fotos(tmp_path):
    for nombre, color in (("a.png", (255, 0, 0, 255)), ("b.png", (0, 255, 0, 255))):
        Image.new("RGBA", (400, 500), color).save(tmp_path / nombre)
    catalogo = {
        "fotos": [
            {"archivo": "a.png", "expresion": "sorpresa", "usar": True},
            {"archivo": "b.png", "expresion": "serio, brazos cruzados", "usar": True},
            {"archivo": "prohibida.png", "expresion": "sorpresa", "usar": False},
        ]
    }
    (tmp_path / "catalogo.json").write_text(json.dumps(catalogo))
    return tmp_path


def test_catalogo_nunca_ofrece_fotos_no_permitidas(tmp_path):
    c = _carpeta_fotos(tmp_path)
    assert fotos.expresiones_disponibles(c) == ["sorpresa", "serio"]
    for semilla in map(str, range(20)):
        assert fotos.elegir("sorpresa", semilla, c)["archivo"] != "prohibida.png"
    assert fotos.elegir("serio", "x", c)["archivo"] == "b.png"
    assert fotos.elegir("inexistente", "x", c)["usar"] is True  # sin coincidencia, otra permitida


def test_recorte_conserva_la_figura_completa_sin_cortar_los_lados(tmp_path):
    img = Image.new("RGBA", (1000, 800), (0, 0, 0, 0))
    img.paste(Image.new("RGBA", (400, 500), (9, 9, 9, 255)), (300, 100))  # cuerpo
    img.paste(Image.new("RGBA", (1000, 60), (9, 9, 9, 255)), (0, 400))  # brazos extendidos
    img.save(tmp_path / "figura.png")
    salida = fotos.recorte(tmp_path / "figura.png", tmp_path / "recortes" / "figura.png")
    assert Image.open(salida).size == (1000, 500)  # ajustada a la figura, brazos incluidos


def test_detecta_miembros_cortados_por_el_encuadre_original():
    dentro = Image.new("RGBA", (500, 500), (0, 0, 0, 0))
    dentro.paste(Image.new("RGBA", (200, 400), (9, 9, 9, 255)), (150, 50))
    cortada = dentro.copy()
    cortada.paste(
        Image.new("RGBA", (500, 60), (9, 9, 9, 255)), (0, 200)
    )  # brazos hasta ambos bordes
    assert not fotos.toca_borde(dentro) and fotos.toca_borde(cortada)


def test_ancho_cabeza_ignora_los_brazos_extendidos():
    im = Image.new("RGBA", (1000, 1000), (0, 0, 0, 0))
    im.paste(Image.new("RGBA", (200, 300), (9, 9, 9, 255)), (400, 0))  # cabeza y torso
    im.paste(Image.new("RGBA", (1000, 50), (9, 9, 9, 255)), (0, 500))  # brazos más abajo
    assert fotos.ancho_cabeza(im) == 200


def test_la_foto_no_pisa_el_texto_y_se_ve_el_brazo(tmp_path):
    """La foto ancha (brazos abiertos) se escala para caber a la derecha del texto, sin cortarla."""
    from fabrica.produccion.miniatura_png import ANCHO, _geometria_foto

    img = Image.new("RGBA", (900, 1100), (0, 0, 0, 0))
    img.paste(Image.new("RGBA", (220, 300), (9, 9, 9, 255)), (340, 0))
    img.paste(Image.new("RGBA", (800, 700), (9, 9, 9, 255)), (50, 300))  # brazos dentro de la foto
    img.save(tmp_path / "ancha.png")
    g = _geometria_foto(tmp_path / "ancha.png", texto_derecha=640)
    assert g["left"] >= 640 + 30  # empieza a la derecha del texto
    assert g["tarjeta"] is False and g["left"] + g["w"] == ANCHO  # entera y sin marco


def test_foto_con_miembros_cortados_va_enmarcada_y_dentro_del_lienzo(tmp_path):
    from fabrica.produccion.miniatura_png import ALTO, ANCHO, _geometria_foto

    img = Image.new("RGBA", (900, 1100), (0, 0, 0, 0))
    img.paste(Image.new("RGBA", (220, 300), (9, 9, 9, 255)), (340, 0))
    img.paste(Image.new("RGBA", (900, 700), (9, 9, 9, 255)), (0, 300))  # toca ambos bordes
    img.save(tmp_path / "cortada.png")
    g = _geometria_foto(tmp_path / "cortada.png", texto_derecha=640)
    assert g["tarjeta"] is True
    x, y, w, h = g["caja"]
    assert x >= 640 and x + w <= ANCHO and y >= 0 and y + h <= ALTO  # el marco no pisa el texto


def test_renderiza_los_dos_estilos_y_la_version_de_320(tmp_path):
    c = _carpeta_fotos(tmp_path)
    foto = c / "a.png"
    for estilo in ESTILOS:
        ruta = renderizar(_v(), foto, estilo, tmp_path / f"{estilo}.png")
        assert Image.open(ruta).size == (1280, 720)
        assert Image.open(version_320(ruta)).size == (320, 180)


def test_miniaturas_que_siguen_mal_tras_el_reintento_fallan_con_los_motivos():
    import pytest

    from fabrica.calidad.exigencia import ErrorCalidad

    class LLM:
        def estructurado(self, prompt, esquema, modelo, max_tokens=2048):
            return Miniaturas(a=_v("x " * 9, "x", "serio"), b=_v("y", "y", "serio"))

    with pytest.raises(ErrorCalidad, match="máximo"):
        redactar_miniaturas(LLM(), "m", "titulo", "guion", EXPRESIONES)


def test_catalogo_ausente_o_vacio_da_un_error_claro(tmp_path):
    import pytest

    with pytest.raises(RuntimeError, match="Falta el catálogo"):
        fotos.expresiones_disponibles(tmp_path)
    (tmp_path / "catalogo.json").write_text(json.dumps({"fotos": [{"usar": False}]}))
    with pytest.raises(RuntimeError, match="ninguna foto"):
        fotos.elegir("serio", "semilla", tmp_path)
