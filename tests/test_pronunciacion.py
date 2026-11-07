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


def test_los_terminos_tecnicos_se_escriben_como_se_pronuncian():
    assert para_voz("Crea un worktree en GitHub.") == "Crea un uórktri en Guitjab."
    assert para_voz("Claude, no claudeando.") == "Clod, no claudeando."
    assert para_voz("Un commit, otro Commit.") == "Un cómit, otro Cómit."


def test_los_terminos_vuelven_a_su_grafia_con_tiempos_y_puntuacion():
    original = "Crea un Worktree en GitHub, con la API."
    habladas = _habladas(para_voz(original))
    restauradas = restaurar(habladas)
    assert [p.texto for p in restauradas] == original.split()
    assert [(p.inicio, p.fin) for p in restauradas] == [(p.inicio, p.fin) for p in habladas]


def test_cada_forma_hablada_es_una_sola_palabra():
    from fabrica.voz.pronunciacion import TERMINOS

    assert all(len(h.split()) == 1 and h.isalpha() for h in TERMINOS.values())
    assert len({h.lower() for h in TERMINOS.values()}) == len(TERMINOS)
