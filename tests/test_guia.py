from datetime import date

import httpx
import pytest

from fabrica.canales.telegram import ErrorTelegram, Telegram
from fabrica.estaciones.guia import Guia, Paso, Seccion, redactar_guia, revisar
from fabrica.produccion.guia_pdf import html_guia, renderizar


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


def test_el_html_conserva_secciones_pasos_y_casillas_y_suma_portada_con_indice():
    g = _guia(secciones=4, casillas=9)
    html = html_guia(g, ["https://fuente.test/a"], date(2026, 11, 29), "Perfil de prueba")
    assert html.count('class="seccion"') == 4 and html.count('class="paso"') == 12
    assert html.count('class="caja"') == 9 and "https://fuente.test/a" in html
    assert html.count('<li><span class="n">') == 4  # índice de la portada
    assert "29/11/2026" in html and "Perfil de prueba" in html


def test_el_pdf_lleva_folio_y_pie_en_cada_pagina(tmp_path):
    from pypdf import PdfReader

    lector = PdfReader(renderizar(_guia(), [], tmp_path / "guia.pdf"))
    total = len(lector.pages)
    for i, pagina in enumerate(lector.pages, 1):
        texto = pagina.extract_text()
        assert f"{i} / {total}" in texto and "codeia.dev · Checklist de revisión" in texto


def test_un_titulo_extremo_no_rompe_la_maqueta(tmp_path):
    g = _guia()
    g.titulo = "Titulo" + "extraordinariamente" * 8
    g.checklist = ["Casilla larga que envuelve sin romper la fila " * 3] * 12
    assert renderizar(g, ["https://x.test/" + "a" * 150], tmp_path / "g.pdf").exists()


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
