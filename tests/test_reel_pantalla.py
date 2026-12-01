"""Escenas «captura», «terminal» y «cifra» del reel animado, y la caída cuando una captura falla."""

import logging
import subprocess
import threading
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from playwright.sync_api import sync_playwright

from fabrica.estaciones.reel import Elemento
from fabrica.produccion import reel_animado as modulo
from fabrica.produccion import reel_captura, reel_mp4, reel_sintaxis, reel_tramos
from fabrica.produccion.reel_captura import ErrorCaptura
from tests.guiones_reel import guion
from tests.test_reel_animado import _voz

PAGINA = (
    "<!doctype html><meta charset=utf-8><body style='margin:0;font:32px sans-serif'>"
    "<h1>Claude Code: buenas prácticas</h1><div style='height:700px'></div>"
    "<p id=p><span>Recuenta tus skills</span> antes de instalar más</p><div style='height:600px'></div>"
)


class _Manejador(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(PAGINA.encode())

    def log_message(self, *_):
        pass


@pytest.fixture
def servidor():
    s = ThreadingHTTPServer(("127.0.0.1", 0), _Manejador)
    hilo = threading.Thread(target=s.serve_forever, daemon=True)
    hilo.start()
    yield f"http://127.0.0.1:{s.server_address[1]}/blog/claude"
    s.shutdown()
    s.server_close()
    hilo.join()


@contextmanager
def _pagina(html: str):
    with sync_playwright() as p:
        navegador = p.chromium.launch()
        try:
            page = navegador.new_page(viewport={"width": 1080, "height": 1920})
            errores = []
            page.on("pageerror", lambda e: errores.append(e))
            page.set_content(html, wait_until="load")
            page.evaluate("ajusta()")
            yield page
            assert not errores
        finally:
            navegador.close()


def _con(escena: dict, indice: int = 3):
    t = guion()
    t.escenas[indice] = t.escenas[indice].model_copy(update=escena)
    return t


def _html(t, capturas=None):
    palabras = _voz(t)
    total = palabras[-1].fin + 1
    return modulo.html_reel(t, palabras, total, capturas=capturas), palabras, total


# --- resaltado de sintaxis


def test_el_resaltado_distingue_prompt_programa_opciones_cadenas_y_comentarios():
    clases = {texto: c for c, texto in reel_sintaxis.trozos('$ claude --model opus "hola"')}
    assert clases["$ "] == "p" and clases["claude"] == "cm"
    assert clases["--model"] == "fl" and clases['"hola"'] == "st"
    assert reel_sintaxis.trozos("# cuenta tus skills") == [("co", "# cuenta tus skills")]
    assert reel_sintaxis.trozos("def f(): return 1")[0] == ("kw", "def")
    assert reel_sintaxis.trozos("Listo: sin cambios") == [("sa", "Listo: sin cambios")]


def test_el_codigo_de_la_terminal_se_escapa():
    linea, n = reel_sintaxis.html_linea("$ echo '<b>&</b>'")
    assert "<b>" not in linea and "&lt;b&gt;" in linea and n == len("$ echo '<b>&</b>'")


# --- terminal


def _terminal():
    return _con(
        {
            "tipo": "terminal",
            "titular": "Cuenta tus *skills*",
            "nota": "",
            "elementos": [
                Elemento(texto="$ ls ~/.claude/skills | wc -l", cuando="avisar"),
                Elemento(texto="12", cuando="precio"),
            ],
        }
    )


def test_la_terminal_escribe_las_ordenes_con_el_ritmo_de_t_y_la_salida_despues():
    html, palabras, total = _html(_terminal())
    tramo = reel_tramos.tramos(_terminal(), palabras, total)[3]
    with _pagina(html) as page:
        lineas = "() => [...document.querySelectorAll('.tec')].map(l => ({dentro: +l.dataset.in, dur: +l.dataset.dur}))"
        datos = page.evaluate(lineas)
        escrito = (
            "t => { pinta(t); return [...document.querySelectorAll('.tec')].map(l =>"
            " [...l.querySelectorAll('[data-s]')].map(s => s.firstChild.nodeValue).join('')) }"
        )
        orden, salida = datos
        assert orden["dentro"] >= tramo.inicio and salida["dentro"] > orden["dentro"]
        antes = page.evaluate(escrito, orden["dentro"] - 0.2)
        mitad = page.evaluate(escrito, orden["dentro"] + orden["dur"] / 2)
        despues = page.evaluate(escrito, orden["dentro"] + orden["dur"] + 0.1)
        assert antes[0] == "" and 0 < len(mitad[0]) < len("$ ls ~/.claude/skills | wc -l")
        assert despues[0] == "$ ls ~/.claude/skills | wc -l"
        assert mitad[1] == "" and page.evaluate(escrito, tramo.fin - 0.5)[1] == "12"
        # El mismo instante pinta siempre lo mismo.
        assert page.evaluate(escrito, orden["dentro"] + 0.3) == page.evaluate(
            escrito, orden["dentro"] + 0.3
        )


def test_la_terminal_cabe_en_la_escena_y_en_la_zona_segura():
    html, palabras, total = _html(_terminal())
    inicio = reel_tramos.tramos(_terminal(), palabras, total)[3].fin - 1.0
    with _pagina(html) as page:
        page.evaluate("t => pinta(t)", inicio)
        caja = page.locator(".term.tw").bounding_box()
    assert caja["x"] >= 70 and caja["x"] + caja["width"] <= 1080 - 150
    assert caja["y"] + caja["height"] <= 1920 - 530


# --- captura


def test_capturar_guarda_la_imagen_y_el_punto_del_clic_y_no_vuelve_a_la_red(servidor, tmp_path):
    c = reel_captura.capturar(servidor, tmp_path, clic="Recuenta tus skills", marca="Recuenta")
    assert c.ruta.is_file() and (c.ancho, c.alto) == (1140, 2250)
    assert 0.0 < c.clic[0] < 1.0 and 0.5 < c.clic[1] < 0.8
    assert c.marca is not None and c.marca[2] > 0
    assert c.data_uri().startswith("data:image/jpeg;base64,")
    # La segunda llamada sale de la caché de la carpeta: el JSON guarda las posiciones.
    otra = reel_captura.capturar(servidor, tmp_path, clic="Recuenta tus skills", marca="Recuenta")
    assert otra == c


def test_la_url_de_la_captura_debe_ser_http_y_la_barra_se_lee_sin_esquema(tmp_path):
    with pytest.raises(ErrorCaptura):
        reel_captura.capturar("file:///etc/hosts", tmp_path)
    assert reel_captura.url_visible("https://www.codeia.dev/blog/x/") == "codeia.dev/blog/x"
    assert len(reel_captura.url_visible("https://codeia.dev/" + "a" * 90, 36)) <= 36


def test_la_url_larga_se_recorta_por_el_final_y_conserva_dominio_y_ruta():
    larga = "https://codeia.dev/blog/claude-code-nuevas-best-practices"
    v = reel_captura.url_visible(larga, 36)
    assert v.startswith("codeia.dev/blog/claude-code") and v.endswith("…") and len(v) <= 36
    assert reel_captura.url_visible("https://codeia.dev/blog/x", 36) == "codeia.dev/blog/x"


def test_la_captura_se_muestra_en_un_marco_con_url_legible_cursor_clic_y_marcador(
    servidor, tmp_path
):
    c = reel_captura.capturar(servidor, tmp_path, clic="Recuenta tus skills", marca="Recuenta tus")
    t = _con(
        {
            "tipo": "captura",
            "titular": "",
            "nota": "",
            "elementos": [],
            "url": servidor,
            "clic": "Recuenta tus skills",
            "marca": "Recuenta tus",
            "momento": "cambio de precio",
        }
    )
    html, palabras, total = _html(t, {3: c})
    tramo = reel_tramos.tramos(t, palabras, total, {3: c})[3]
    assert "nav-url" in html and "data:image/jpeg;base64," in html
    with _pagina(html) as page:
        tc = page.evaluate("() => +document.querySelector('.nav').dataset.clic")
        assert tramo.inicio < tc < tramo.fin
        assert (
            page.evaluate(
                "() => parseFloat(getComputedStyle(document.querySelector('.nav-url')).fontSize)"
            )
            >= 28
        )
        medir = """t => { pinta(t); const q = s => document.querySelector(s);
          const cur = q('.nav-cur').getBoundingClientRect(), m = q('.nav-marca').getBoundingClientRect();
          return {tipx: cur.left + cur.width * 3 / 24, tipy: cur.top + cur.height * 2 / 24,
                  mx: m.left + m.width / 2, my: m.top + m.height / 2, marca: +q('.nav-marca').style.opacity,
                  onda: +q('.nav-onda').style.opacity, pag: q('.nav-pag').style.transform} }"""
        antes = page.evaluate(medir, tc - 0.05)
        despues = page.evaluate(medir, tc + 0.3)
        assert antes["marca"] == 0 and antes["onda"] == 0
        assert despues["marca"] == 1 and despues["onda"] > 0
        assert abs(despues["tipx"] - despues["mx"]) < 6 and abs(despues["tipy"] - despues["my"]) < 6
        assert page.evaluate(medir, tc + 0.3) == despues  # determinista
        assert (
            page.evaluate(medir, tramo.inicio + 0.3)["pag"] != despues["pag"]
        )  # la página se mueve


@pytest.mark.parametrize(
    ("marca", "hay_zoom"),
    [("Recuenta tus", True), ("Recuenta tus skills antes de instalar más", False)],
)
def test_el_objetivo_queda_entero_dentro_del_marco_tras_el_zoom_y_el_desplazamiento(
    servidor, tmp_path, marca, hay_zoom
):
    c = reel_captura.capturar(servidor, tmp_path, clic="Recuenta", marca=marca)
    t = _con({"tipo": "captura", "titular": "", "nota": "", "elementos": [], "url": servidor,
              "clic": "Recuenta", "marca": marca, "momento": "cambio de precio"})  # fmt: skip
    html, palabras, total = _html(t, {3: c})
    tramo = reel_tramos.tramos(t, palabras, total, {3: c})[3]
    medir = """t => { pinta(t); const q = s => document.querySelector(s);
      const v = q('.nav-vista').getBoundingClientRect(), m = q('.nav-marca').getBoundingClientRect();
      const z = new DOMMatrix(q('.nav-pag').style.transform).a;
      return {izq: m.left - v.left, der: v.right - m.right, arr: m.top - v.top, aba: v.bottom - m.bottom,
              z, alto: v.height} }"""
    with _pagina(html) as page:
        tc = page.evaluate("() => +document.querySelector('.nav').dataset.clic")
        pasos = [tramo.inicio + 0.3 + i * (tc - tramo.inicio) / 10 for i in range(11)]
        for instante in pasos + [tc + 0.3, tramo.fin - 0.1]:
            m = page.evaluate(medir, instante)
            assert m["izq"] >= 0 and m["der"] >= 0, (instante, m)  # nunca se corta por los lados
        final = page.evaluate(medir, tc + 0.3)
        assert final["arr"] >= 0 and final["aba"] >= 0, final  # entero también en vertical
        assert (final["z"] > 1.01) is hay_zoom and final["z"] <= 1.25 + 1e-6
        assert page.evaluate(medir, tc + 0.3) == final  # determinista
        esc = page.evaluate("() => document.querySelector('.escena').offsetHeight")
        assert final["alto"] >= esc - 200  # el marco aprovecha la altura libre de la escena


def test_una_escena_captura_sin_imagen_no_rompe_la_pagina():
    t = _con(
        {"tipo": "captura", "titular": "", "nota": "", "elementos": [], "url": "https://x.dev"}
    )
    html, _, _ = _html(t)
    assert 'class="nav' not in html and "<section" in html


# --- caída cuando la captura falla


def test_si_la_captura_falla_la_escena_pasa_a_titular_con_aviso(tmp_path):
    t = _con(
        {
            "tipo": "captura",
            "rotulo": "Qué dice la guía",
            "titular": "",
            "nota": "algo",
            "elementos": [],
            "url": "http://127.0.0.1:1/",
        }
    )
    hechas, avisos = reel_captura.capturar_escenas(t, tmp_path)
    assert hechas == {} and len(avisos) == 1 and "escena 4" in avisos[0]
    caido = reel_captura.sin_capturas_fallidas(t, hechas)
    assert caido.escenas[3].tipo == "titular" and caido.escenas[3].titular == "Qué Dice La Guía"
    assert caido.escenas[3].nota == "" and [e.tipo for e in caido.escenas].count("captura") == 0
    assert t.escenas[3].tipo == "captura"  # el guion original no se toca


def test_el_montaje_sigue_adelante_si_una_captura_falla_y_deja_aviso_en_el_log(
    tmp_path, monkeypatch, caplog
):
    def falla(*_a, **_k):
        raise ErrorCaptura("TimeoutError: sin respuesta")

    monkeypatch.setattr(reel_captura, "capturar", falla)
    t = _con(
        {
            "tipo": "captura",
            "titular": "Lo dice la guía",
            "nota": "",
            "elementos": [],
            "url": "https://codeia.dev/x",
        }
    )
    palabras = [p.__class__(p.texto, p.inicio / 50, p.fin / 50) for p in _voz(t)]
    total = 2.0
    voz = tmp_path / "voz.mp3"
    subprocess.run(
        [
            reel_mp4._FFMPEG,
            "-y",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=300:duration=2",
            str(voz),
        ],
        check=True,
    )
    with caplog.at_level(logging.WARNING, logger="fabrica.reel"):
        v = modulo.montar_animado(t, palabras, voz, tmp_path / "reel.mp4", total, carpeta=tmp_path)
    assert (tmp_path / "reel.mp4").is_file() and (v.ancho, v.alto) == (1080, 1920)
    assert any("La captura de https://codeia.dev/x falló" in a for a in v.avisos)
    assert any("falló" in r.message for r in caplog.records)


# --- cifra


def test_la_cifra_cuenta_hasta_su_valor_y_la_barra_se_llena():
    t = _con({"tipo": "cifra", "titular": "85%", "nota": "de acierto", "barra": 0}, 6)
    html, _, _ = _html(t)
    with _pagina(html) as page:
        ini = page.evaluate("() => +document.querySelector('[data-n]').dataset.in")
        leer = """t => { pinta(t); return [document.querySelector('[data-n]').textContent,
                 document.querySelector('[data-barra]').style.width] }"""
        cero = page.evaluate(leer, ini)
        medio = page.evaluate(leer, ini + 0.5)
        final = page.evaluate(leer, ini + 3)
        assert cero == ["0%", "0%"] and final == ["85%", "85%"]
        assert 0 < int(medio[0].rstrip("%")) < 85 and 0 < float(medio[1].rstrip("%")) < 85
        assert page.evaluate(leer, ini + 0.5) == medio


def test_la_cifra_respeta_decimales_millares_y_la_barra_del_guion():
    for cifra, final in (("3,5x", "3,5x"), ("1.200", "1.200"), ("40 horas", "40 horas")):
        t = _con({"tipo": "cifra", "titular": cifra, "nota": "", "barra": 60}, 6)
        html, _, _ = _html(t)
        with _pagina(html) as page:
            ini = page.evaluate("() => +document.querySelector('[data-n]').dataset.in")
            assert (
                page.evaluate(
                    "t => { pinta(t); return document.querySelector('[data-n]').textContent }",
                    ini + 3,
                )
                == final
            )
            assert (
                page.evaluate(
                    "t => { pinta(t); return document.querySelector('[data-barra]').style.width }",
                    ini + 3,
                )
                == "60%"
            )


def test_una_cifra_sin_numero_o_sin_barra_sigue_pintandose():
    t = _con({"tipo": "cifra", "titular": "3", "nota": "tareas", "barra": 0}, 6)
    html, _, _ = _html(t)
    assert "data-n=" in html and "data-barra=" not in html
    t = _con({"tipo": "cifra", "titular": "Cero", "nota": "", "barra": 0}, 6)
    html, _, _ = _html(t)
    assert "data-n=" not in html and ">Cero<" in html


# --- caché dañada, clave, cierre del navegador y avisos en el log


def _escena_captura(url):
    return _con(
        {
            "tipo": "captura",
            "titular": "Lo dice la guía",
            "nota": "",
            "elementos": [],
            "url": url,
        }
    )


@pytest.mark.parametrize("contenido", ["{truncado", "{}", '{"ancho": 1, "alto": 2, "clic": 5}'])
def test_una_cache_danada_se_borra_y_se_vuelve_a_capturar(servidor, tmp_path, contenido, caplog):
    c = reel_captura.capturar(servidor, tmp_path, clic="Recuenta")
    c.ruta.with_suffix(".json").write_text(contenido, encoding="utf-8")
    with caplog.at_level(logging.WARNING, logger="fabrica.reel"):
        otra = reel_captura.capturar(servidor, tmp_path, clic="Recuenta")
    assert otra.ruta.is_file() and 0 < otra.clic[0] < 1
    assert "caché" in caplog.text


def test_una_cache_danada_con_la_pagina_caida_cae_a_error_de_captura(tmp_path):
    url = "http://127.0.0.1:1/"
    base = tmp_path / f"captura-{reel_captura._clave(url, '', '')}"
    base.with_suffix(".jpg").write_bytes(b"x")
    base.with_suffix(".json").write_text("{", encoding="utf-8")
    with pytest.raises(ErrorCaptura):
        reel_captura.capturar(url, tmp_path)
    assert not base.with_suffix(".jpg").exists() and not base.with_suffix(".json").exists()


def test_la_clave_de_cache_depende_de_la_vista_y_la_escala(monkeypatch):
    antes = reel_captura._clave("https://a.dev/", "c", "m")
    monkeypatch.setattr(reel_captura, "ESCALA", 2.0)
    assert reel_captura._clave("https://a.dev/", "c", "m") != antes
    monkeypatch.setattr(reel_captura, "ESCALA", 1.5)
    monkeypatch.setattr(reel_captura, "VISTA_ANCHO", 800)
    assert reel_captura._clave("https://a.dev/", "c", "m") != antes


def test_un_fallo_al_cerrar_el_navegador_no_tapa_el_error_original(tmp_path, monkeypatch, caplog):
    class Pagina:
        def goto(self, *_a, **_k):
            raise RuntimeError("fallo original de la página")

    class Navegador:
        def new_page(self, **_k):
            return Pagina()

        def close(self):
            raise RuntimeError("cierre roto")

    class Chromium:
        def launch(self):
            return Navegador()

    class P:
        chromium = Chromium()

    @contextmanager
    def fake():
        yield P()

    monkeypatch.setattr(reel_captura, "sync_playwright", fake)
    with (
        caplog.at_level(logging.WARNING, logger="fabrica.reel"),
        pytest.raises(ErrorCaptura, match="fallo original"),
    ):
        reel_captura.capturar("https://codeia.dev/x", tmp_path)
    assert "cerrar el navegador" in caplog.text


def test_el_aviso_de_captura_fallida_se_registra_en_el_momento(tmp_path, monkeypatch, caplog):
    def falla(*_a, **_k):
        raise ErrorCaptura("TimeoutError: sin respuesta")

    monkeypatch.setattr(reel_captura, "capturar", falla)
    with caplog.at_level(logging.WARNING, logger="fabrica.reel"):
        _, avisos = reel_captura.capturar_escenas(_escena_captura("https://codeia.dev/x"), tmp_path)
    assert avisos and avisos[0] in caplog.text
