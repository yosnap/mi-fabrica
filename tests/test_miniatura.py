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


def test_recorte_busto_conserva_la_parte_alta_y_limita_la_proporcion(tmp_path):
    img = Image.new("RGBA", (1000, 500), (0, 0, 0, 0))
    img.paste(Image.new("RGBA", (1000, 500), (9, 9, 9, 255)))  # figura ancha opaca
    img.save(tmp_path / "ancha.png")
    salida = fotos.recorte_busto(tmp_path / "ancha.png", tmp_path / "recortes" / "ancha.png")
    ancho, alto = Image.open(salida).size
    assert alto == 350 and ancho == int(350 * fotos.PROPORCION_MAX)


def test_renderiza_los_dos_estilos_y_la_version_de_320(tmp_path):
    c = _carpeta_fotos(tmp_path)
    foto = c / "a.png"
    for estilo in ESTILOS:
        ruta = renderizar(_v(), foto, estilo, tmp_path / f"{estilo}.png")
        assert Image.open(ruta).size == (1280, 720)
        assert Image.open(version_320(ruta)).size == (320, 180)
