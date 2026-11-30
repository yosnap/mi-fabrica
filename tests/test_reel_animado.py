"""El reel animado: tiempos de escenas y elementos a partir de la voz, y la página que se pinta."""

import re
import subprocess

import pytest
from playwright.sync_api import sync_playwright

from fabrica.produccion import reel_animado as modulo
from fabrica.produccion import reel_mp4, reel_tramos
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
    tramos = reel_tramos.tramos(t, palabras, 90.0)
    assert tramos[0].inicio == 0.0
    n_gancho = len(t.escenas[0].texto.split())
    assert tramos[1].inicio == pytest.approx(n_gancho * 0.5 - reel_tramos.ANTICIPO_ESCENA)
    assert [a.fin for a in tramos[:-1]] == [b.inicio for b in tramos[1:]]
    assert tramos[-1].fin > 90.0  # la última no se desvanece


def test_si_la_voz_no_trae_las_mismas_palabras_que_el_guion_falla():
    t = guion()
    with pytest.raises(ErrorMontaje, match="palabras"):
        reel_tramos.tramos(t, _voz(t)[:-1], 90.0)


def test_los_elementos_aparecen_con_sus_palabras_y_en_orden():
    t = guion()
    tarjetas = reel_tramos.tramos(t, _voz(t), 90.0)[2]
    (t1, p1), (t2, p2) = tarjetas.elementos()
    assert p1 < p2 and t1 < t2  # las dos empiezan por «¿La puedo»: la segunda busca tras la primera
    assert t1 == pytest.approx(tarjetas.palabras[p1].inicio - reel_tramos.ANTICIPO)


def test_un_elemento_que_la_voz_no_dice_se_reparte_dentro_de_la_escena():
    t = guion()
    t.escenas[1].elementos[1].cuando = "inexistente"
    lista = reel_tramos.tramos(t, _voz(t), 90.0)[1]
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
    for nombre in ("a.mp3", "b.m4a", "notas.txt", "._a.mp3"):
        (tmp_path / nombre).write_bytes(b"x")
    elegida = modulo.musica_para(tmp_path, "r1")
    assert elegida.name in ("a.mp3", "b.m4a") and elegida == modulo.musica_para(tmp_path, "r1")
    assert "amix" in " ".join(modulo._audio(60.0, elegida))
    assert "amix" not in " ".join(modulo._audio(60.0, None))


def test_todo_lo_que_entra_en_una_escena_se_ve_antes_de_que_acabe():
    # Pasos cortos al final del tramo: sin tope entrarían con la escena ya desvaneciéndose.
    t = guion("Cuatro. Repasas. Cinco. Activas.")
    html = modulo.html_reel(t, _voz(t), 90.0)
    for seccion in html.split('<section class="escena')[1:-1]:  # la última no se desvanece
        fin = float(re.search(r'data-a="([\d.]+)"', seccion).group(1))
        entradas = [float(x) for x in re.findall(r'data-(?:in|tic)="([\d.]+)"', seccion)]
        assert entradas and max(entradas) <= fin - 0.5


def test_el_texto_del_guion_no_puede_romper_la_pagina():
    t = guion()
    palabras = _voz(t)
    palabras[9] = Palabra("</script>__ESCENAS__", palabras[9].inicio, palabras[9].fin)
    html = modulo.html_reel(t, palabras, 90.0)
    assert html.count("</script>") == 1 and html.count('<section class="escena') == len(t.escenas)


def _audio_de_prueba(ruta, segundos: float):
    subprocess.run(
        [reel_mp4._FFMPEG, "-y", "-v", "error", "-f", "lavfi", "-i",
         f"sine=frequency=300:duration={segundos}", str(ruta)],
        check=True,
    )  # fmt: skip
    return ruta


def test_pinta_la_pagina_y_monta_el_mp4_con_y_sin_musica(tmp_path):
    t = guion()
    palabras = [Palabra(p.texto, p.inicio / 50, p.fin / 50) for p in _voz(t)]  # todo en 1,5 s
    total = 2.0
    html = modulo.html_reel(t, palabras, total)
    with sync_playwright() as p:
        navegador = p.chromium.launch()
        page = navegador.new_page(viewport={"width": 1080, "height": 1920})
        errores = []
        page.on("pageerror", lambda e: errores.append(e))
        page.set_content(html, wait_until="load")
        factores = page.evaluate("ajusta()")
        page.evaluate("t => pinta(t)", 1.0)
        navegador.close()
    assert not errores and len(factores) == len(t.escenas) and min(factores) > 0.7

    voz = _audio_de_prueba(tmp_path / "voz.mp3", total)
    musica = _audio_de_prueba(tmp_path / "con espacios.mp3", 0.7)  # más corta: se repite
    rota = tmp_path / "rota.mp3"
    rota.write_bytes(b"no es audio")
    for pista, aviso in ((None, False), (musica, False), (rota, True)):
        v = modulo.montar_animado(t, palabras, voz, tmp_path / "reel.mp4", total, pista)
        assert (v.ancho, v.alto, v.con_audio) == (1080, 1920, True)
        assert v.duracion == pytest.approx(total, abs=0.2)
        assert any("no se pudo mezclar" in a for a in v.avisos) is aviso


def test_los_elementos_no_repiten_el_numero_ni_la_marca_que_ya_pone_la_plantilla():
    t = guion()
    t.escenas[4].elementos[0].texto = "1. Saca la lista"
    t.escenas[1].elementos[0].texto = "✓ Investiga un tema"
    html = modulo.html_reel(t, _voz(t), 90.0)
    assert "1. Saca la lista" not in html and "<div>Saca la lista</div>" in html
    assert "✓" not in html.split("<script>")[0]


def test_los_pasos_nunca_entran_antes_que_el_anterior():
    t = guion()
    pasos = t.escenas[4]
    pasos.elementos[0].cuando = " ".join(pasos.texto.split()[-2:])  # el primero apunta al final
    pasos.elementos[1].cuando = "inexistente"
    tramo = reel_tramos.tramos(t, _voz(t), 90.0)[4]
    momentos = [m for m, _ in tramo.elementos()]
    assert momentos == sorted(momentos)
