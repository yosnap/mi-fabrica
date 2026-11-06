import pytest

from fabrica.calidad.exigencia import ErrorCalidad
from fabrica.marca import WEB
from fabrica.video_largo.ficha import Ficha, descripcion, escribir_ficha, redactar_ficha, revisar

CAPITULOS = "0:00 Inicio\n5:00 Agentes\n"


def _ficha(**c):
    return Ficha(
        **{
            "titulo": "Agentes en la práctica",
            "resumen": "Vemos agentes.",
            "etiquetas": ["ia"],
            **c,
        }
    )


class LLMFalso:
    def __init__(self, *respuestas):
        self.respuestas = list(respuestas)

    def estructurado(self, prompt, esquema, modelo, max_tokens=2048):
        return self.respuestas.pop(0)


def test_revisa_longitudes():
    assert revisar(_ficha()) == []
    assert revisar(_ficha(titulo="x" * 100))
    assert revisar(_ficha(etiquetas=["a"] * 13))


def test_reintenta_y_luego_falla():
    assert redactar_ficha(LLMFalso(_ficha(titulo=""), _ficha()), "m", CAPITULOS, "") == _ficha()
    with pytest.raises(ErrorCalidad):
        redactar_ficha(LLMFalso(_ficha(titulo=""), _ficha(titulo="")), "m", CAPITULOS, "")


def test_la_descripcion_lleva_resumen_capitulos_y_web(tmp_path):
    texto = descripcion(_ficha(), CAPITULOS)
    assert texto.startswith("Vemos agentes.")
    assert "📌 Contenido\n0:00 Inicio" in texto
    assert WEB in texto
    escribir_ficha(_ficha(etiquetas=["#ia", " mcp ", ""]), CAPITULOS, tmp_path)
    assert (tmp_path / "etiquetas-youtube.txt").read_text() == "ia\nmcp\n"
    assert (tmp_path / "descripcion-youtube.txt").read_text() == texto
