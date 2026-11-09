import pytest

from fabrica.calidad.exigencia import ErrorCalidad
from fabrica.calidad.hechos import Clasificacion, Clasificaciones
from fabrica.estaciones.carrusel import (
    Carrusel,
    Diapositiva,
    Visual,
    redactar_carrusel,
    texto_visible,
)
from fabrica.estaciones.reel import TextoReel, redactar_reel

HECHOS = ["Hago proyectos a medida y automatizaciones con n8n para empresas."]


def _reel(fragmento: str) -> TextoReel:
    palabras = " ".join(["palabra"] * 60)
    return TextoReel(
        titulo="¿Qué tareas puedes dejarle a un agente?",
        ganchos=["¿Qué tareas puedes dejarle a un agente?", "Uno", "Dos"],
        diapositivas=[1, 2, 3],
        fragmentos=[
            palabras,
            fragmento,
            "Pásate por codeia.dev y únete a nuestra comunidad en Discord.",
        ],
    )


def _carrusel(
    titulo: str = "Delega lo verificable", visual: str = "Lo reversible se puede delegar"
) -> Carrusel:
    ds = [Diapositiva(titulo=f"Idea {i}", texto="Apoyo breve.") for i in range(5)]
    ds[1] = Diapositiva(titulo=titulo, visual=Visual(tipo="lista", lineas=[visual]))
    ds.append(Diapositiva(titulo="Súmate en codeia.dev"))
    return Carrusel(diapositivas=ds, pie_de_post="Cuéntanos qué delegas")


class LLM:
    """Escribe lo que se le dé y clasifica como vivencia sin respaldo las frases con «lo hago yo»."""

    def __init__(self, *escritos):
        self.escritos, self.prompts = list(escritos), []

    def estructurado(self, prompt, esquema, modelo, max_tokens=2048):
        self.prompts.append(prompt)
        if esquema is Clasificaciones:
            lineas = [x for x in prompt.split("<guion>")[1].splitlines() if x.startswith("[")]
            veredictos = []
            for linea in lineas:
                numero = int(linea[1 : linea.index("]")])
                if "hago yo" in linea or "Delego" in linea:
                    veredictos.append(Clasificacion(frase=numero, tipo="vivencia", hecho=None))
                elif "nuestra comunidad" in linea:
                    veredictos.append(Clasificacion(frase=numero, tipo="narracion", hecho=None))
            return Clasificaciones(frases=veredictos)
        return self.escritos.pop(0)


def test_el_reel_con_una_vivencia_inventada_se_reintenta_y_se_corrige():
    llm = LLM(
        _reel("Ahora piensa en el aviso real a clientes: activar el envío real lo hago yo."),
        _reel(
            "Ahora piensa en el aviso real a clientes: activar el envío real conviene supervisarlo."
        ),
    )
    t = redactar_reel(llm, "m", "guion", ["a", "b", "c"], hechos=HECHOS)
    assert "supervisarlo" in t.fragmentos[1]
    assert any("No consta en tus hechos" in p for p in llm.prompts if "versión anterior" in p)


def test_el_reel_que_sigue_inventando_falla_en_vez_de_salir():
    llm = LLM(
        _reel("Ahora piensa en el aviso real a clientes: eso lo hago yo siempre."),
        _reel("Ahora piensa en el aviso real a clientes: eso también lo hago yo."),
    )
    with pytest.raises(ErrorCalidad, match="No consta en tus hechos"):
        redactar_reel(llm, "m", "guion", ["a", "b", "c"], hechos=HECHOS)


def test_el_reel_recibe_los_hechos_y_no_pasa_por_el_revisor_sin_ellos():
    llm = LLM(_reel("Ahora piensa en el aviso real a clientes: eso lo hago yo siempre."))
    redactar_reel(llm, "m", "guion", ["a", "b", "c"])  # sin hechos: sin revisión, como antes
    assert "hechos_de_paulo" not in llm.prompts[0]
    llm = LLM(
        _reel("Ahora piensa en el aviso real a clientes: conviene supervisar ese envío siempre.")
    )
    redactar_reel(llm, "m", "guion", ["a", "b", "c"], hechos=HECHOS)
    assert "n8n para empresas" in llm.prompts[0]


def test_el_texto_visible_incluye_graficos_y_pie_de_post():
    t = texto_visible(_carrusel(visual="Me quedo con lo irreversible"))
    assert "Me quedo con lo irreversible" in t and "Cuéntanos qué delegas" in t


def test_un_grafico_en_primera_persona_sin_respaldo_obliga_a_corregir_el_carrusel():
    llm = LLM(
        _carrusel(visual="Delego lo reversible"), _carrusel(visual="Conviene delegar lo reversible")
    )
    c = redactar_carrusel(llm, "m", "guion", hechos=HECHOS)
    assert c.diapositivas[1].visual.lineas == ["Conviene delegar lo reversible"]


def test_el_revisor_usa_el_modelo_de_revision():
    modelos = []

    class Registro(LLM):
        def estructurado(self, prompt, esquema, modelo, max_tokens=2048):
            modelos.append((esquema.__name__, modelo))
            return super().estructurado(prompt, esquema, modelo, max_tokens)

    redactar_carrusel(
        Registro(_carrusel()), "texto", "guion", hechos=HECHOS, modelo_revision="razon"
    )
    assert ("Clasificaciones", "razon") in modelos and ("Carrusel", "texto") in modelos


@pytest.mark.parametrize(
    ("frase", "bloquea"),
    [
        ("Si nunca habéis abierto una terminal, hoy vamos paso a paso.", False),
        ("Aunque nunca hayáis abierto una terminal, lo vemos juntos.", False),
        ("Si nunca has usado un agente, empieza por una tarea pequeña.", False),
        ("Llevamos 5 años con clientes y siempre lo hacemos así.", True),
        ("Nunca he tenido un cliente que no revise el diff.", True),
    ],
)
def test_nunca_y_siempre_del_espectador_no_se_toman_por_experiencia_de_paulo(frase, bloquea):
    from fabrica.calidad.hechos import _experiencia_de_paulo

    assert _experiencia_de_paulo(frase) is bloquea
