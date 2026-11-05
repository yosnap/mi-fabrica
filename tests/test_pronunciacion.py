from fabrica.voz.elevenlabs import Palabra
from fabrica.voz.pronunciacion import para_voz, restaurar


def _habladas(texto: str) -> list[Palabra]:
    return [Palabra(w, i * 0.5, i * 0.5 + 0.4) for i, w in enumerate(texto.split())]


def test_la_web_se_escribe_como_se_pronuncia():
    assert para_voz("Pásate por codeia.dev, y ya.") == "Pásate por Codeía punto dev, y ya."
    assert para_voz("Mira CodeIA.dev.") == "Mira Codeía punto dev."
    assert para_voz("Sin web aquí.") == "Sin web aquí."


def test_al_volver_la_web_se_junta_con_sus_tiempos_y_su_puntuacion():
    palabras = _habladas("Pásate por Codeía punto dev, y ya.")
    restauradas = restaurar(palabras)
    assert [p.texto for p in restauradas] == ["Pásate", "por", "codeia.dev,", "y", "ya."]
    web = restauradas[2]
    assert (web.inicio, web.fin) == (palabras[2].inicio, palabras[4].fin)


def test_el_recuento_de_palabras_coincide_con_el_texto_original():
    original = "Pásate por codeia.dev, y por la comunidad."
    restauradas = restaurar(_habladas(para_voz(original)))
    assert len(restauradas) == len(original.split())


def test_no_toca_frases_parecidas():
    palabras = _habladas("Codeía punto final dev")
    assert [p.texto for p in restaurar(palabras)] == ["Codeía", "punto", "final", "dev"]
