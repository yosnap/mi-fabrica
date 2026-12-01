"""El reel animado: tiempos de escenas y elementos a partir de la voz, y la página que se pinta."""

import json
import re
import subprocess

import pytest
from PIL import Image
from playwright.sync_api import sync_playwright

from fabrica.produccion import reel_animado as modulo
from fabrica.produccion import reel_mp4, reel_tramos, zona_segura
from fabrica.produccion.reel_mp4 import ErrorMontaje
from fabrica.voz.elevenlabs import Palabra
from tests.guiones_reel import guion, guion_con_interfaz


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
    assert "&lt;tus&gt; clientes</span>" in html and "<tus>" not in html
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


def test_la_etiqueta_de_publico_es_fija_y_se_escapa_y_sin_ella_no_se_pinta():
    t = guion()
    sin = modulo.html_reel(t, _voz(t), 90.0)
    assert 'id="publico"' not in sin.split("<script>")[0]
    t.publico = "Para quien <programa> con Claude"
    con = modulo.html_reel(t, _voz(t), 90.0)
    assert '<div id="publico">Para quien &lt;programa&gt; con Claude</div>' in con
    assert "__" not in con.split("<script>")[0]


def test_el_titular_se_parte_en_dos_lineas_con_la_segunda_en_degradado():
    t = guion()
    t.escenas[3].titular = "Avisar a tus clientes"
    html = modulo.html_reel(t, _voz(t), 90.0)
    assert '<span class="grad">' in html and "--o:#ff7a18" in html
    assert "#7c3aed" in html and "background-clip:text" in html


@pytest.mark.parametrize("ui", ["calendario", "panel", "terminal", "chat"])
def test_cada_variante_de_interfaz_llena_sus_elementos_en_orden(ui):
    t = guion_con_interfaz(ui)
    html = modulo.html_reel(t, _voz(t), 90.0)
    seccion = html.split('<section class="escena')[4]
    assert "Claude</div>" in seccion and 'data-fx="pop"' in seccion  # chip de la herramienta
    entradas = [float(x) for x in re.findall(r'data-in="([\d.]+)"', seccion)]
    assert entradas == sorted(entradas) and len(entradas) >= 3
    assert "Math.random" not in html
    if ui == "terminal":
        assert "$</span> Claude" in seccion
    if ui == "calendario":
        assert seccion.count('class="conf a"') == 16


def test_el_cierre_pinta_las_dos_columnas_el_sello_y_la_web():
    t = guion()
    html = modulo.html_reel(t, _voz(t), 90.0)
    cierre = html.split('<section class="escena')[-1]
    assert "Es para ti" in cierre and "No es para ti" in cierre
    assert cierre.count("<li>") == len(t.escenas[-1].para_ti) + len(t.escenas[-1].no_para_ti)
    assert "codeia.dev</div>" in cierre


def test_el_cierre_antiguo_sin_columnas_sigue_igual():
    t = guion()
    t.escenas[-1].para_ti, t.escenas[-1].no_para_ti = [], []
    cierre = modulo.html_reel(t, _voz(t), 90.0).split('<section class="escena')[-1]
    assert "Más trucos y guías" in cierre and "Es para ti" not in cierre


def test_el_texto_de_la_interfaz_se_escapa():
    t = guion_con_interfaz("chat")
    t.escenas[3].elementos[0].texto = "<b>hola</b>"
    html = modulo.html_reel(t, _voz(t), 90.0)
    assert "&lt;b&gt;hola" in html and "<b>hola" not in html


def test_sin_avatar_el_comando_de_montaje_no_cambia(tmp_path, monkeypatch):
    comandos = []
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda cmd, **_: comandos.append(cmd) or subprocess.CompletedProcess(cmd, 0, "", ""),
    )
    modulo._ffmpeg(tmp_path, tmp_path / "voz.mp3", tmp_path / "r.mp4", 10.0, None)
    cmd = comandos[0]
    assert "-filter_complex" not in cmd and cmd[cmd.index("-map") + 1] == "0:v"
    assert cmd.count("-i") == 2
    modulo._ffmpeg(tmp_path, tmp_path / "voz.mp3", tmp_path / "r.mp4", 10.0, tmp_path / "m.mp3")
    assert comandos[1].count("-filter_complex") == 1


def test_con_avatar_la_pagina_deja_libre_el_hueco_y_el_recuadro_cae_en_la_zona_segura():
    t = guion()
    sin = modulo.html_reel(t, _voz(t), 90.0)
    con = modulo.html_reel(t, _voz(t), 90.0, con_avatar=True)
    assert '<body class="">' in sin and '<body class="con-avatar">' in con
    alto = lambda h: int(re.search(r"ALTO_ESCENA = (\d+)", h).group(1))
    assert alto(con) < alto(sin)
    x, y = modulo.caja_avatar()
    assert x + modulo.AVATAR_ANCHO <= zona_segura.ANCHO - zona_segura.MARGEN_DERECHO
    assert y + modulo.AVATAR_ALTO <= zona_segura.ALTO - zona_segura.MARGEN_INFERIOR
    assert y >= zona_segura.MARGEN_SUPERIOR + modulo.ESCENA_Y - 70


def _pixel(video, tmp_path, nombre, x, y):
    png = tmp_path / f"{nombre}.png"
    subprocess.run(
        [reel_mp4._FFMPEG, "-y", "-v", "error", "-ss", "1.0", "-i", str(video), "-frames:v", "1",
         str(png)],
        check=True,
    )  # fmt: skip
    with Image.open(png) as im:
        return im.convert("RGB").getpixel((x, y))


def test_el_avatar_se_pone_en_su_recuadro_con_las_esquinas_redondeadas(tmp_path):
    t = guion()
    palabras = [Palabra(p.texto, p.inicio / 50, p.fin / 50) for p in _voz(t)]
    total = 2.0
    voz = _audio_de_prueba(tmp_path / "voz.mp3", total)
    avatar = tmp_path / "avatar.mp4"
    subprocess.run(
        [reel_mp4._FFMPEG, "-y", "-v", "error", "-f", "lavfi", "-i",
         "color=c=0x00c800:s=720x1280:d=1:r=30", "-pix_fmt", "yuv420p", str(avatar)],
        check=True,
    )  # fmt: skip
    con = modulo.montar_animado(t, palabras, voz, tmp_path / "con.mp4", total, None, avatar)
    assert (con.ancho, con.alto) == (1080, 1920)
    assert not any("avatar" in a for a in con.avisos)
    x, y = modulo.caja_avatar()
    centro = _pixel(tmp_path / "con.mp4", tmp_path, "centro", x + 180, y + 240)
    esquina = _pixel(tmp_path / "con.mp4", tmp_path, "esquina", x + 1, y + 1)
    assert centro[1] > 150 and centro[0] < 60 and centro[2] < 60  # el verde del avatar
    assert not (esquina[1] > 150 and esquina[0] < 60)  # la esquina redondeada deja ver la página


def test_un_avatar_que_no_existe_o_no_es_vídeo_da_aviso_y_el_reel_sale_igual(tmp_path):
    t = guion()
    palabras = [Palabra(p.texto, p.inicio / 50, p.fin / 50) for p in _voz(t)]
    voz = _audio_de_prueba(tmp_path / "voz.mp3", 2.0)
    sin_video = tmp_path / "solo-audio.mp4"
    sin_video.write_bytes(b"no es video")
    for avatar in (tmp_path / "no-existe.mp4", sin_video):
        v = modulo.montar_animado(t, palabras, voz, tmp_path / "r.mp4", 2.0, None, avatar)
        assert (v.ancho, v.alto, v.con_audio) == (1080, 1920, True)
        assert any("sale sin él" in a for a in v.avisos)


def _png_mascota(ruta):
    Image.new("RGBA", (40, 32), (120, 60, 200, 255)).save(ruta)
    return ruta


def test_sin_el_png_de_la_mascota_la_pagina_no_la_pinta(tmp_path, monkeypatch):
    monkeypatch.setattr(modulo, "MASCOTA", tmp_path / "no-existe.png")
    t = guion()
    sin = modulo.html_reel(t, _voz(t), 90.0)
    assert 'id="mascota"' not in sin and "<img" in sin  # el logo sigue
    alto = lambda h: int(re.search(r"ALTO_ESCENA = (\d+)", h).group(1))
    monkeypatch.setattr(modulo, "MASCOTA", _png_mascota(tmp_path / "m.png"))
    assert alto(modulo.html_reel(t, _voz(t), 90.0)) < alto(
        sin
    )  # con ella, la escena le deja su franja


def test_con_la_mascota_cada_escena_lleva_su_icono_y_cae_en_la_zona_segura(tmp_path, monkeypatch):
    monkeypatch.setattr(modulo, "MASCOTA", _png_mascota(tmp_path / "m.png"))
    t = guion_con_interfaz("terminal")
    html = modulo.html_reel(t, _voz(t), 90.0)
    assert html.count('id="mascota"') == 1 and "data:image/png;base64," in html
    iconos = json.loads(re.search(r"ICONOS = (\[.*?\]);", html).group(1).replace("\\u003c", "<"))
    assert len(iconos) == len(t.escenas) and all(i.startswith("<svg") for i in iconos)
    assert iconos[0] != iconos[1] and any('polyline points="4 17 10 11 4 5"' in i for i in iconos)
    y = int(re.search(r"#mascota\{[^}]*top:(\d+)px", html).group(1))
    assert y + modulo.MASCOTA_ALTO <= zona_segura.ALTO - zona_segura.MARGEN_INFERIOR
    assert "Math.random" not in html


def test_la_mascota_se_pinta_y_cambia_de_icono_con_la_escena(tmp_path, monkeypatch):
    monkeypatch.setattr(modulo, "MASCOTA", _png_mascota(tmp_path / "m.png"))
    t = guion()
    html = modulo.html_reel(t, _voz(t), 90.0)
    with sync_playwright() as p:
        navegador = p.chromium.launch()
        try:
            page = navegador.new_page(
                viewport={"width": zona_segura.ANCHO, "height": zona_segura.ALTO}
            )
            page.set_content(html, wait_until="load")
            page.evaluate("pinta(0.5)")
            gancho = page.inner_html("#insignia")
            page.evaluate("pinta(10)")
            assert page.inner_html("#insignia") != gancho
            lee = "() => document.getElementById('mascota').style.transform"
            page.evaluate("pinta(3)")
            primera = page.evaluate(lee)
            page.evaluate("pinta(7)")
            page.evaluate("pinta(3)")
            assert page.evaluate(lee) == primera
        finally:
            navegador.close()
