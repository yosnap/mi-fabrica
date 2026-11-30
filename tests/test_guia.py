from datetime import date
from html import escape

import httpx
import pytest

from fabrica.canales.telegram import ErrorTelegram, Telegram
from fabrica.estaciones.guia import Guia, Paso, Seccion, redactar_guia, revisar
from fabrica.produccion.guia_pdf import _pie, html_guia, renderizar


def _guia(
    secciones: int = 3, casillas: int = 8, cierre: str = "Os esperamos en codeia.dev"
) -> Guia:
    sec = [
        Seccion(
            titulo=f"Sección {i}",
            intro="Introducción de la sección.",
            pasos=[
                Paso(titulo=f"Paso {j}", detalle="Detalle práctico del paso. " * 4)
                for j in range(3)
            ],
        )
        for i in range(secciones)
    ]
    return Guia(
        titulo="Checklist de revisión",
        subtitulo="Para revisar lo que entrega tu agente",
        introduccion="Una introducción " * 30,
        secciones=sec,
        checklist=[f"He comprobado el punto {i}" for i in range(casillas)],
        cierre=cierre,
    )


def test_revisar_acepta_una_guia_correcta():
    assert revisar(_guia()) == []


def test_revisar_detecta_estructura_cierre_y_tercera_persona():
    g = _guia(secciones=2, casillas=3, cierre="Hasta pronto")
    g.introduccion = "Este es el método que usa Paulo."
    problemas = revisar(g)
    assert len(problemas) == 4  # secciones, checklist, cierre sin web, tercera persona
    assert any("Paulo" in p for p in problemas)


def test_redactar_reintenta_una_vez_con_los_motivos():
    class LLM:
        def __init__(self):
            self.prompts, self.respuestas = [], [_guia(casillas=2), _guia()]

        def estructurado(self, prompt, esquema, modelo, max_tokens=2048):
            self.prompts.append(prompt)
            return self.respuestas.pop(0)

    llm = LLM()
    g = redactar_guia(llm, "m", "tema", "guion")
    assert len(g.checklist) == 8 and len(llm.prompts) == 2
    assert (
        "checklist" in llm.prompts[1]
        and "segunda persona del singular" in llm.prompts[0]
        and "vosotros" in llm.prompts[0]
    )


def test_renderiza_un_pdf_con_texto_seleccionable_y_las_fuentes(tmp_path):
    from pypdf import PdfReader

    ruta = renderizar(_guia(), ["https://fuente.test/a"], tmp_path / "g" / "guia.pdf")
    lector = PdfReader(ruta)
    texto = "".join(p.extract_text() for p in lector.pages)
    assert 3 <= len(lector.pages) <= 8
    assert "Checklist de revisión" in texto and "https://fuente.test/a" in texto


def test_el_html_conserva_los_textos_de_secciones_pasos_y_casillas():
    g = _guia(secciones=4, casillas=9)
    html = html_guia(g, ["https://fuente.test/a"], date(2026, 11, 29), "Perfil de prueba")
    textos = [g.titulo, g.subtitulo, g.introduccion.strip(), g.cierre, "Márcalo según avances."]
    for s in g.secciones:
        textos += [s.titulo, s.intro] + [t for p in s.pasos for t in (p.titulo, p.detalle)]
    textos += g.checklist + ["https://fuente.test/a"]
    assert [t for t in textos if escape(t) not in html] == []
    assert html.count('<li><span class="n">') == 4  # índice de la portada
    assert "29/11/2026" in html and "Perfil de prueba" in html


def test_sin_fecha_la_portada_no_inventa_la_de_hoy():
    html = html_guia(_guia(), [], None, "Perfil de prueba")
    assert '<div class="datos">Perfil de prueba</div>' in html


def test_el_html_escapa_titulo_casillas_cierre_y_pie():
    g = _guia(cierre="Cierre <i>codeia.dev</i>")
    g.titulo = "<script>alert(1)</script> & co"
    g.checklist[0] = "<script>x</script>"
    html = html_guia(g, ["https://x.test/?a=1&b=<b>"], date(2026, 11, 29), "<b>Perfil</b>")
    assert "<script>" not in html and "<i>" not in html and "<b>" not in html
    assert "&lt;script&gt;alert(1)&lt;/script&gt; &amp; co" in html
    assert "&lt;b&gt;Perfil&lt;/b&gt;" in html
    pie = _pie(g)
    assert "<script>" not in pie and "&lt;script&gt;" in pie


def test_el_pie_extraido_muestra_el_titulo_literal(tmp_path):
    from pypdf import PdfReader

    g = _guia()
    g.titulo = "Guía <b>& comillas</b>"
    lector = PdfReader(renderizar(g, [], tmp_path / "guia.pdf", perfil="<i>Marca</i>"))
    assert "codeia.dev · Guía <b>& comillas</b>" in lector.pages[1].extract_text()
    assert "<i>Marca</i>" in lector.pages[0].extract_text()


def test_el_pdf_lleva_folio_y_pie_en_cada_pagina(tmp_path):
    from pypdf import PdfReader

    lector = PdfReader(renderizar(_guia(), [], tmp_path / "guia.pdf"))
    total = len(lector.pages)
    for i, pagina in enumerate(lector.pages, 1):
        texto = pagina.extract_text()
        assert f"{i} / {total}" in texto and "codeia.dev · Checklist de revisión" in texto


def test_un_titulo_extremo_no_rompe_la_maqueta(tmp_path):
    from pypdf import PdfReader

    g = _guia()
    titulo = "Titulo" + "extraordinariamente" * 8
    g.titulo = titulo
    g.checklist = ["Casilla larga que envuelve sin romper la fila " * 3] * 12
    url = "https://x.test/" + "a" * 150
    lector = PdfReader(renderizar(g, [url], tmp_path / "g.pdf"))
    total = len(lector.pages)
    portada = lector.pages[0].extract_text().replace("\n", "")
    assert 3 <= total <= 8
    assert titulo in portada and "Sección 0" in portada and "Sección 2" in portada
    for i, pagina in enumerate(lector.pages, 1):
        assert f"{i} / {total}" in pagina.extract_text()
    assert url in "".join(p.extract_text() for p in lector.pages).replace("\n", "")


def test_renderizar_rechaza_un_pdf_demasiado_largo(tmp_path):
    g = _guia()
    g.introduccion = "palabra " * 9000
    with pytest.raises(RuntimeError, match="páginas"):
        renderizar(g, [], tmp_path / "larga.pdf")


def test_enviar_documento_sube_el_fichero_sin_filtrar_el_token(tmp_path):
    f = tmp_path / "guia.pdf"
    f.write_bytes(b"%PDF-1.4 contenido")
    vistos = {}

    def manejador(req: httpx.Request) -> httpx.Response:
        vistos["ruta"], vistos["cuerpo"] = req.url.path, req.content
        return httpx.Response(200, json={"ok": True, "result": {}})

    bot = Telegram("TOKEN-SECRETO", 42, httpx.Client(transport=httpx.MockTransport(manejador)))
    bot.enviar_documento(f, "Guía")
    assert vistos["ruta"].endswith("/sendDocument") and b'filename="guia.pdf"' in vistos["cuerpo"]
    malo = Telegram(
        "TOKEN-SECRETO",
        42,
        httpx.Client(
            transport=httpx.MockTransport(
                lambda r: httpx.Response(400, json={"ok": False, "description": "bad"})
            )
        ),
    )
    with pytest.raises(ErrorTelegram) as e:
        malo.enviar_documento(f)
    assert "TOKEN-SECRETO" not in str(e.value)


def test_guia_que_sigue_mal_tras_el_reintento_falla_con_los_motivos():
    from fabrica.calidad.exigencia import ErrorCalidad

    class LLM:
        def estructurado(self, prompt, esquema, modelo, max_tokens=2048):
            return _guia(secciones=1)

    with pytest.raises(ErrorCalidad, match="secciones"):
        redactar_guia(LLM(), "m", "tema", "guion")


def test_tras_el_reintento_se_recorta_lo_que_sobra_en_vez_de_perder_la_guia():
    larga = _guia(secciones=7, casillas=20)
    larga.secciones[0].pasos = larga.secciones[0].pasos * 3  # 9 pasos

    class LLM:
        def estructurado(self, prompt, esquema, modelo, max_tokens=2048):
            return larga

    g = redactar_guia(LLM(), "m", "titulo", "guion")
    assert revisar(g) == [] and len(g.secciones) == 5 and len(g.checklist) == 12


def _paso_guia(monkeypatch, tmp_path, run_id):
    from types import SimpleNamespace

    from fabrica.orquestacion import flujo

    vistos = {}
    monkeypatch.setattr(
        flujo, "cargar", lambda: SimpleNamespace(artefactos_dir=tmp_path), raising=True
    )
    monkeypatch.setattr(flujo, "crear_cliente", lambda a: (None, None))
    monkeypatch.setattr(flujo, "modelo_para", lambda *a: "m")
    monkeypatch.setattr(flujo, "redactar_guia", lambda *a: _guia())
    monkeypatch.setattr(flujo, "_limpiar", lambda *a: None)
    monkeypatch.setattr(flujo.repo, "teleprompter_final", lambda r: "guion")
    monkeypatch.setattr(flujo.repo, "registrar_artefacto", lambda *a: None)
    monkeypatch.setattr(flujo, "_nombre_visible", lambda perfil: f"Visible de {perfil}")

    def falso(guia, fuentes, ruta, fecha=None, perfil=""):
        vistos.update(fecha=fecha, perfil=perfil)
        ruta.parent.mkdir(parents=True, exist_ok=True)
        ruta.write_bytes(b"%PDF")
        return ruta

    monkeypatch.setattr(flujo, "renderizar_guia", falso)
    flujo.producir_guia(run_id, "Titulo", [])
    return vistos


@pytest.mark.parametrize(
    ("run_id", "fecha", "perfil"),
    [
        ("fabrica-codeia-2026-11-03", date(2026, 11, 3), "Visible de codeia"),
        ("fabrica-otro-2026-11-03-b", date(2026, 11, 3), "Visible de otro"),
        ("fabrica-2026-11-04", date(2026, 11, 4), "Visible de codeia"),  # formato antiguo
    ],
)
def test_el_paso_pasa_la_fecha_de_la_corrida_y_el_nombre_del_perfil(
    monkeypatch, tmp_path, run_id, fecha, perfil
):
    vistos = _paso_guia(monkeypatch, tmp_path, run_id)
    assert vistos == {"fecha": fecha, "perfil": perfil}
