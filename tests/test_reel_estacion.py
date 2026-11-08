import pytest

from fabrica.calidad.exigencia import ErrorCalidad
from fabrica.estaciones.reel import TextoReel, redactar_reel, revisar, texto_hablado


def _texto(n: int = 4, palabras: int = 80, cierre: str = "Pásate por codeia.dev") -> TextoReel:
    por_frag = palabras // n
    frags = [" ".join(["palabra"] * por_frag) for _ in range(n - 1)]
    frags.append(" ".join(["palabra"] * (por_frag - 3)) + " " + cierre)
    return TextoReel(
        titulo="¿Sabes qué es un worktree?",
        ganchos=["¿Sabes qué es un worktree?", "Tu rama no es la única", "Dos ramas a la vez"],
        diapositivas=list(range(1, n + 1)),
        fragmentos=frags,
    )


class LLM:
    def __init__(self, *respuestas):
        self.prompts, self.respuestas = [], list(respuestas)

    def estructurado(self, prompt, esquema, modelo, max_tokens=2048):
        self.prompts.append(prompt)
        return self.respuestas.pop(0)


def test_revisar_acepta_un_texto_correcto():
    assert revisar(_texto(), 9) == []


def test_revisar_detecta_longitud_fragmentos_y_falta_de_invitacion():
    problemas = revisar(_texto(3, 40, cierre="Gracias"), 9)
    assert len(problemas) == 2  # palabras, sin codeia.dev


def test_revisar_exige_tres_ganchos_y_titulo_entre_ellos():
    t = _texto()
    t.ganchos = ["uno", "dos"]
    assert any("3 ganchos" in p for p in revisar(t, 9))
    t.ganchos = ["uno", "dos", "tres"]
    assert any("3 ganchos" in p for p in revisar(t, 9))


def test_revisar_detecta_fragmentos_vacios():
    t = _texto()
    t.fragmentos[1] = "  "
    assert any("vacíos" in p for p in revisar(t, 9))


def test_revisar_rechaza_pies_de_diapositiva_telegraficos():
    problemas = revisar(_texto(4, 28), 9)  # 7 palabras por fragmento
    assert any("frases completas" in p for p in problemas)


def test_revisar_exige_tres_o_cuatro_diapositivas_validas():
    assert any("entre 3 y 4" in p for p in revisar(_texto(2, 80), 9))
    assert any("entre 3 y 4" in p for p in revisar(_texto(5, 80), 9))
    fuera = _texto(3, 80)
    fuera.diapositivas = [1, 2, 12]
    assert any("entre 1 y 9" in p for p in revisar(fuera, 9))
    desordenadas = _texto(3, 80)
    desordenadas.diapositivas = [3, 1, 2]
    assert any("ascendente" in p for p in revisar(desordenadas, 9))


def test_texto_hablado_une_los_fragmentos():
    assert (
        texto_hablado(
            TextoReel(
                titulo="Un título corto", diapositivas=[1, 2], fragmentos=["Hola.", " Adiós "]
            )
        )
        == "Hola. Adiós"
    )


def test_reintenta_una_vez_con_los_motivos():
    llm = LLM(_texto(3, 40), _texto())
    t = redactar_reel(llm, "m", "guion", ["a", "b", "c", "d"])
    assert len(t.fragmentos) == 4 and len(llm.prompts) == 2
    assert "entre 65 y 85" in llm.prompts[1]


def test_si_sigue_mal_tras_el_reintento_falla():
    llm = LLM(_texto(3, 40), _texto(3, 40))
    with pytest.raises(ErrorCalidad):
        redactar_reel(llm, "m", "guion", ["a", "b", "c", "d"])
    assert len(llm.prompts) == 2


def test_revisar_exige_un_titulo_de_3_a_10_palabras():
    corto = _texto()
    corto.titulo = "Worktrees"
    assert any("título" in p for p in revisar(corto, 9))
    largo = _texto()
    largo.titulo = " ".join(["palabra"] * 11)
    assert any("título" in p for p in revisar(largo, 9))


def test_el_prompt_pide_tres_ganchos_y_ritmo_hablado():
    llm = LLM(_texto())
    redactar_reel(llm, "m", "guion", ["a", "b", "c", "d"])
    assert "tres distintos" in llm.prompts[0] and "Ritmo para la voz" in llm.prompts[0]
