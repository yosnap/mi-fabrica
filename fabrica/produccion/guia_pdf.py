"""Renderiza la guía a PDF A4 con la marca de CodeIA, apta para imprimir (fondo claro).

Comprobaciones de calidad tras renderizar: entre 3 y 8 páginas y texto seleccionable (accesible).
"""

import base64
from datetime import date
from html import escape
from pathlib import Path

from playwright.sync_api import sync_playwright
from pypdf import PdfReader

from fabrica import marca
from fabrica.estaciones.guia import Guia

PAGINAS = (3, 8)
TINTA, SUAVE, FILETE = "#1b1530", "#463d63", "#e6dcf5"
TEXTO_MIN = 600  # caracteres extraíbles: si el PDF fuera una imagen, no sería accesible


def _logo() -> str:
    return "data:image/png;base64," + base64.b64encode(marca.LOGO.read_bytes()).decode()


def html_guia(g: Guia, fuentes: list[str], fecha: date | None = None, perfil: str = "") -> str:
    secciones = "".join(
        f"""<section class="seccion"><h2><span class="n">{i}</span>{escape(s.titulo)}</h2>
<p class="intro">{escape(s.intro)}</p>
{"".join(f'<div class="paso"><h3>{escape(p.titulo)}</h3><p>{escape(p.detalle)}</p></div>' for p in s.pasos)}
</section>"""
        for i, s in enumerate(g.secciones, 1)
    )
    indice = "".join(
        f'<li><span class="n">{i}</span>{escape(s.titulo)}</li>'
        for i, s in enumerate(g.secciones, 1)
    )
    casillas = "".join(f'<li><span class="caja"></span>{escape(c)}</li>' for c in g.checklist)
    enlaces = "".join(f"<li>{escape(u)}</li>" for u in fuentes)
    fuentes_html = (
        f'<h4>Fuentes consultadas</h4><ul class="fuentes">{enlaces}</ul>' if fuentes else ""
    )
    dia = fecha.strftime("%d/%m/%Y") if fecha else ""
    datos = " · ".join(escape(d) for d in (perfil, dia) if d)
    return f"""<!doctype html><html lang="es"><meta charset="utf-8"><title>{escape(g.titulo)}</title><style>
@page{{size:A4}}
*{{box-sizing:border-box}}
body{{overflow-wrap:anywhere;margin:0;font-family:{marca.FUENTE};color:{TINTA};font-size:10.5pt;line-height:1.55}}
.portada{{height:255mm;display:flex;flex-direction:column;gap:9mm;break-after:page}}
.portada img{{width:26mm;align-self:flex-start}}
.barra{{width:24mm;height:1.6mm;border-radius:1mm;background:linear-gradient(90deg,{marca.VIOLETA},{marca.MAGENTA})}}
.portada h1{{font-size:32pt;line-height:1.05;margin:22mm 0 0;color:{marca.VIOLETA};max-width:150mm}}
.portada .sub{{font-size:13.5pt;line-height:1.3;color:{SUAVE};max-width:130mm}}
.portada .datos{{font-size:10.5pt;line-height:1.4;color:{SUAVE}}}
.indice{{list-style:none;margin:auto 0 0;padding:6mm 0 0;border-top:0.3mm solid {FILETE};
display:grid;gap:3mm;font-size:10pt;line-height:1.3}}
.indice li{{display:flex;gap:3mm;align-items:center}}
.indice .n{{min-width:6mm;height:6mm;line-height:6mm;font-size:9pt}}
.texto{{max-width:140mm}}
.intro-general{{font-size:11.5pt;line-height:1.5;color:{SUAVE};margin:0 0 8mm}}
h2{{font-size:16pt;line-height:1.2;margin:0 0 3mm;padding-top:5.2mm;
background:linear-gradient(90deg,{marca.VIOLETA},{marca.MAGENTA}) no-repeat left top/24mm 1.2mm;color:{marca.VIOLETA};display:flex;gap:3mm;
align-items:center;break-after:avoid}}
.n{{flex:none;display:inline-block;min-width:8mm;height:8mm;border-radius:50%;background:{marca.VIOLETA};
color:#fff;text-align:center;line-height:8mm;font-size:11pt;font-weight:700}}
h3{{font-size:11.5pt;line-height:1.25;margin:0 0 2mm;break-after:avoid}}
.seccion{{margin-bottom:8mm}}
.intro{{margin:0 0 4mm;font-size:11.5pt;line-height:1.5;color:{SUAVE}}}
.paso{{margin:0 0 5mm;padding:3mm 0 0 7mm;border-top:0.3mm solid {FILETE};break-inside:avoid}}
.paso p{{margin:0}}
.checklist ul{{list-style:none;padding:0;margin:4mm 0}}
.checklist li{{display:flex;gap:4mm;align-items:center;min-height:9mm;padding:1.5mm 0;
border-bottom:0.2mm solid {FILETE};font-size:11pt;line-height:1.4;break-inside:avoid}}
.caja{{flex:none;width:5mm;height:5mm;border:0.5mm solid {marca.VIOLETA};border-radius:1mm}}
.cierre{{margin-top:8mm;padding:6mm;border-radius:3mm;background:#f4eefc;break-inside:avoid}}
h4{{margin:8mm 0 2mm;font-size:8.5pt;line-height:1.4;color:{SUAVE}}}
.fuentes{{font-size:8.5pt;line-height:1.4;color:{SUAVE};list-style:none;padding:0;margin:0;columns:2;column-gap:8mm}}
.fuentes li{{break-inside:avoid;margin-bottom:1.5mm}}
</style><body>
<div class="portada"><img src="{_logo()}" alt="CodeIA"><div class="barra"></div>
<h1>{escape(g.titulo)}</h1><div class="sub">{escape(g.subtitulo)}</div>
<div class="datos">{datos}</div><ol class="indice">{indice}</ol></div>
<div class="texto"><p class="intro-general">{escape(g.introduccion)}</p>
{secciones}</div>
<section class="checklist texto"><h2>Checklist</h2><p class="intro">Márcalo según avances.</p>
<ul>{casillas}</ul>
<div class="cierre">{escape(g.cierre)}</div>{fuentes_html}</section>
</body></html>"""


def _pie(g: Guia) -> str:
    estilo = (
        f"font:8pt {escape(marca.FUENTE)};color:{SUAVE};box-sizing:border-box;width:100%;padding:0 20mm;"
        "display:flex;justify-content:space-between;gap:6mm"
    )
    corte = "flex:1 1 0;min-width:0;overflow:hidden;white-space:nowrap;text-overflow:ellipsis"
    return (
        f'<div style="{estilo}"><span style="{corte}">{marca.WEB} · {escape(g.titulo)}</span>'
        '<span style="flex:none;white-space:nowrap"><span class="pageNumber"></span> / '
        '<span class="totalPages"></span></span></div>'
    )


def renderizar(
    g: Guia, fuentes: list[str], destino: Path, fecha: date | None = None, perfil: str = ""
) -> Path:
    """Escribe el PDF en `destino`; falla si no cumple las comprobaciones de calidad."""
    destino.parent.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        navegador = p.chromium.launch()
        page = navegador.new_page()
        page.set_content(html_guia(g, fuentes, fecha, perfil))
        page.pdf(
            path=destino,
            format="A4",
            print_background=True,
            display_header_footer=True,
            header_template="<span></span>",
            footer_template=_pie(g),
            margin={"top": "18mm", "bottom": "18mm", "left": "20mm", "right": "20mm"},
        )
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
