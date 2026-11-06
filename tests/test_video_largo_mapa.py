import json

import pytest

from fabrica.calidad.exigencia import ErrorCalidad
from fabrica.video_largo.mapa import (
    Capitulo,
    Idea,
    MapaContenido,
    Prescindible,
    Tramo,
    escribir_mapa,
    generar_mapa,
    revisar,
)

DURACION = 1000.0


def _mapa(**cambios):
    base = {
        "capitulos": [Capitulo(t=0, titulo="Inicio"), Capitulo(t=300, titulo="Agentes")],
        "ideas": [Idea(t=100, texto="Los agentes no sustituyen el criterio")],
        "demos": [Tramo(desde=320, hasta=600)],
        "prescindibles": [Prescindible(desde=700, hasta=730, motivo="charla ajena")],
        "esperas": [Tramo(desde=800, hasta=860)],
    }
    return MapaContenido(**{**base, **cambios})


def test_un_mapa_correcto_no_da_problemas():
    assert revisar(_mapa(), DURACION) == []


@pytest.mark.parametrize(
    ("cambios", "fragmento"),
    [
        ({"capitulos": [Capitulo(t=5, titulo="Tarde")]}, "segundo 0"),
        ({"capitulos": [Capitulo(t=0, titulo="A"), Capitulo(t=0, titulo="")]}, "vacío"),
        ({"capitulos": [Capitulo(t=0, titulo="A"), Capitulo(t=50, titulo="B" * 80)]}, "más de 60"),
        ({"demos": [Tramo(desde=10, hasta=5000)]}, "fuera del vídeo"),
        ({"esperas": [Tramo(desde=90, hasta=80)]}, "después de empezar"),
        (
            {"prescindibles": [Prescindible(desde=0, hasta=500)]},
            "Los prescindibles suman",
        ),
        ({"ideas": [Idea(t=1, texto="x" * 90)]}, "más de 70"),
    ],
)
def test_detecta_los_problemas(cambios, fragmento):
    assert any(fragmento in p for p in revisar(_mapa(**cambios), DURACION))


class LLMFalso:
    def __init__(self, *respuestas):
        self.respuestas = list(respuestas)
        self.prompts: list[str] = []

    def estructurado(self, prompt, esquema, modelo, max_tokens=2048):
        self.prompts.append(prompt)
        return self.respuestas.pop(0)


def test_reintenta_una_vez_con_los_motivos():
    malo = _mapa(capitulos=[Capitulo(t=9, titulo="Tarde")])
    llm = LLMFalso(malo, _mapa())
    assert generar_mapa(llm, "m", "0 hola", DURACION) == _mapa()
    assert "segundo 0" in llm.prompts[1]


def test_si_sigue_mal_tras_reintentar_falla():
    malo = _mapa(capitulos=[Capitulo(t=9, titulo="Tarde")])
    with pytest.raises(ErrorCalidad):
        generar_mapa(LLMFalso(malo, malo), "m", "0 hola", DURACION)


def test_el_fichero_tiene_el_formato_de_la_skill(tmp_path):
    ruta = escribir_mapa(_mapa(), tmp_path / "mapa.json")
    datos = json.loads(ruta.read_text(encoding="utf-8"))
    assert set(datos) == {"capitulos", "ideas", "demos", "prescindibles", "esperas"}
    assert datos["capitulos"][0] == {"t": 0.0, "titulo": "Inicio"}
    assert datos["demos"][0] == {"desde": 320.0, "hasta": 600.0}
