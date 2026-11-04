"""Renderiza la guía a PDF A4 con la marca de CodeIA, apta para imprimir (fondo claro).

Comprobaciones de calidad tras renderizar: entre 3 y 8 páginas y texto seleccionable (accesible).
"""

import base64
from html import escape
from pathlib import Path

from playwright.sync_api import sync_playwright
from pypdf import PdfReader

from fabrica import marca
from fabrica.estaciones.guia import Guia

PAGINAS = (3, 8)
TEXTO_MIN = 600  # caracteres extraíbles: si el PDF fuera una imagen, no sería accesible


def _logo() -> str:
    return "data:image/png;base64," + base64.b64encode(marca.LOGO.read_bytes()).decode()


def html_guia(g: Guia, fuentes: list[str]) -> str:
    secciones = "".join(
        f"""<section class="seccion"><h2><span class="n">{i}</span>{escape(s.titulo)}</h2>
<p class="intro">{escape(s.intro)}</p>
{"".join(f'<div class="paso"><h3>{escape(p.titulo)}</h3><p>{escape(p.detalle)}</p></div>' for p in s.pasos)}
</section>"""
        for i, s in enumerate(g.secciones, 1)
    )
    casillas = "".join(f'<li><span class="caja"></span>{escape(c)}</li>' for c in g.checklist)
    enlaces = "".join(f"<li>{escape(u)}</li>" for u in fuentes)
    fuentes_html = (
        f'<h4>Fuentes consultadas</h4><ul class="fuentes">{enlaces}</ul>' if fuentes else ""
    )
    return f"""<!doctype html><html lang="es"><meta charset="utf-8"><title>{escape(g.titulo)}</title><style>
@page{{size:A4;margin:18mm 16mm}}
*{{box-sizing:border-box}}
body{{margin:0;font-family:{marca.FUENTE};color:#1b1530;font-size:11.5pt;line-height:1.5}}
.portada{{height:255mm;display:flex;flex-direction:column;justify-content:center;gap:10mm;
page-break-after:always}}
.portada img{{width:62mm}}
.portada h1{{font-size:34pt;line-height:1.08;margin:0;color:{marca.VIOLETA}}}
.portada .sub{{font-size:15pt;color:#463d63}}
.barra{{width:40mm;height:3mm;border-radius:2mm;background:linear-gradient(90deg,{marca.VIOLETA},{marca.MAGENTA})}}
.intro-general{{font-size:12.5pt;margin-bottom:8mm}}
h2{{font-size:17pt;margin:0 0 3mm;color:{marca.VIOLETA};display:flex;gap:3mm;align-items:center}}
.n{{display:inline-block;min-width:9mm;height:9mm;border-radius:50%;background:{marca.MAGENTA};color:#fff;
text-align:center;line-height:9mm;font-size:12pt}}
h3{{font-size:12.5pt;margin:0 0 1mm}}
.seccion{{margin-bottom:9mm}}
.intro{{margin:0 0 4mm;color:#463d63}}
.paso{{margin:0 0 4mm;padding-left:4mm;break-inside:avoid}}
.paso p{{margin:0}}
.checklist{{break-before:page}}
.checklist ul{{list-style:none;padding:0;margin:4mm 0}}
.checklist li{{display:flex;gap:4mm;align-items:flex-start;margin-bottom:4mm;font-size:12pt}}
.caja{{flex:none;width:6mm;height:6mm;border:0.6mm solid {marca.VIOLETA};border-radius:1.2mm;margin-top:0.6mm}}
.cierre{{margin-top:8mm;padding:6mm;border-radius:3mm;background:#f4eefc}}
h4{{margin:8mm 0 2mm;font-size:10.5pt;color:#463d63}}
.fuentes{{font-size:8.5pt;color:#463d63;padding-left:5mm;word-break:break-all}}
</style><body>
<div class="portada"><img src="{_logo()}" alt="CodeIA"><div class="barra"></div>
<h1>{escape(g.titulo)}</h1><div class="sub">{escape(g.subtitulo)}</div></div>
<p class="intro-general">{escape(g.introduccion)}</p>
{secciones}
<section class="checklist"><h2>Checklist</h2><p class="intro">Márcalo según avances.</p>
<ul>{casillas}</ul>
<div class="cierre">{escape(g.cierre)}</div>{fuentes_html}</section>
</body></html>"""


def renderizar(g: Guia, fuentes: list[str], destino: Path) -> Path:
    """Escribe el PDF en `destino`; falla si no cumple las comprobaciones de calidad."""
    destino.parent.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        navegador = p.chromium.launch()
        page = navegador.new_page()
        page.set_content(html_guia(g, fuentes))
        page.pdf(path=destino, format="A4", print_background=True, prefer_css_page_size=True)
        navegador.close()
    lector = PdfReader(destino)
    paginas = len(lector.pages)
    texto = "".join(p.extract_text() or "" for p in lector.pages)
    if not PAGINAS[0] <= paginas <= PAGINAS[1]:
        raise RuntimeError(
            f"La guía tiene {paginas} páginas; debe tener entre {PAGINAS[0]} y {PAGINAS[1]}"
        )
    if len(texto) < TEXTO_MIN:
        raise RuntimeError("El PDF no contiene texto seleccionable suficiente")
    return destino
