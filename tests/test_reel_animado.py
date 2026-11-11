"""El reel animado: tiempos de escenas y elementos a partir de la voz, y la página que se pinta."""

import pytest

from fabrica.produccion import reel_animado as modulo
from fabrica.produccion.reel_mp4 import ErrorMontaje
from fabrica.voz.elevenlabs import Palabra
from tests.guiones_reel import guion


def _voz(t) -> list[Palabra]:
    """Una palabra cada medio segundo."""
    palabras = " ".join(t.fragmentos).split()
    return [Palabra(p, i * 0.5, i * 0.5 + 0.4) for i, p in enumerate(palabras)]


def test_cada_escena_entra_con_la_primera_palabra_de_su_tramo():
    t = guion()
    palabras = _voz(t)
    tramos = modulo.tramos(t, palabras, 90.0)
    assert tramos[0].inicio == 0.0
    n_gancho = len(t.escenas[0].texto.split())
    assert tramos[1].inicio == pytest.approx(n_gancho * 0.5 - modulo.ANTICIPO_ESCENA)
    assert [a.fin for a in tramos[:-1]] == [b.inicio for b in tramos[1:]]
    assert tramos[-1].fin > 90.0  # la última no se desvanece


def test_si_la_voz_no_trae_las_mismas_palabras_que_el_guion_falla():
    t = guion()
    with pytest.raises(ErrorMontaje, match="palabras"):
        modulo.tramos(t, _voz(t)[:-1], 90.0)


def test_los_elementos_aparecen_con_sus_palabras_y_en_orden():
    t = guion()
    tarjetas = modulo.tramos(t, _voz(t), 90.0)[2]
    (t1, p1), (t2, p2) = tarjetas.elementos()
    assert p1 < p2 and t1 < t2  # las dos empiezan por «¿La puedo»: la segunda busca tras la primera
    assert t1 == pytest.approx(tarjetas.palabras[p1].inicio - modulo.ANTICIPO)


def test_un_elemento_que_la_voz_no_dice_se_reparte_dentro_de_la_escena():
    t = guion()
    t.escenas[1].elementos[1].cuando = "inexistente"
    lista = modulo.tramos(t, _voz(t), 90.0)[1]
    momentos = [m for m, _ in lista.elementos()]
    assert all(lista.inicio < m < lista.fin for m in momentos)


def test_la_pagina_lleva_las_escenas_numera_los_pasos_seguidos_y_escapa_el_texto():
    t = guion()
    t.escenas[3].titular = "Avisar a <tus> clientes"
    html = modulo.html_reel(t, _voz(t), 90.0)
    assert html.count('<section class="escena') == len(t.escenas)
    assert "__" not in html.split("<script>")[0]
    assert "Avisar a &lt;tus&gt; clientes" in html
    assert '<span class="mg">agente</span>' in html
    for n in range(1, 6):
        assert f">{n}</div><div>" in html
    assert html.count("codeia.dev</div>") == 1


def test_la_musica_es_opcional_y_estable_por_corrida(tmp_path):
    assert modulo.musica_para(tmp_path / "no-existe", "r1") is None
    assert modulo.musica_para(tmp_path, "r1") is None
    for nombre in ("a.mp3", "b.m4a", "notas.txt"):
        (tmp_path / nombre).write_bytes(b"x")
    elegida = modulo.musica_para(tmp_path, "r1")
    assert elegida.name in ("a.mp3", "b.m4a") and elegida == modulo.musica_para(tmp_path, "r1")
    assert "amix" in " ".join(modulo._audio(60.0, elegida))
    assert "amix" not in " ".join(modulo._audio(60.0, None))
