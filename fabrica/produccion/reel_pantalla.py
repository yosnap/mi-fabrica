"""Escenas «captura» y «terminal» del reel animado: una página real en un marco de navegador y una
terminal que se escribe sola. La plantilla las anima a partir de los atributos `data-*` de aquí."""

from html import escape

from fabrica.produccion import zona_segura as zona
from fabrica.produccion.reel_captura import url_visible
from fabrica.produccion.reel_escenas import _rotulo, _titular
from fabrica.produccion.reel_sintaxis import html_linea
from fabrica.produccion.reel_tramos import _Tramo

VISTA_ANCHO = zona.ANCHO - zona.MARGEN_IZQUIERDO - zona.MARGEN_DERECHO  # el ancho de una escena
BORDE_MARCO = 2  # el borde del marco: la página llena solo lo de dentro
PAG_ANCHO = VISTA_ANCHO - 2 * BORDE_MARCO
RESERVA_MARCO = (
    160  # rótulo, barra del navegador y bordes: lo que el marco gasta además de la vista
)
VISTA_ALTO_MIN = 320
CHARS_POR_SEGUNDO = 20  # ritmo al escribir una orden
LARGO_URL_BARRA = 36  # lo que cabe en la barra a 30 px
SALIDA_SEGUNDOS = 0.3  # las líneas de salida salen casi de golpe


def alto_vista(escena_alto: int) -> int:
    """Lo que se ve de la página: toda la altura libre de la escena menos rótulo y barra del marco."""
    return max(VISTA_ALTO_MIN, escena_alto - RESERVA_MARCO)


def _objetivo(c, ancho: float, alto: float) -> tuple[float, float, float, float]:
    """Caja (x0, y0, x1, y1, en px de la página mostrada) que debe verse entera: el texto marcado y
    el punto del clic."""
    px, py = c.clic[0] * ancho, c.clic[1] * alto
    if not c.marca:
        return px, py, px, py
    x, y, w, h = c.marca
    return (
        min(x * ancho, px),
        min(y * alto, py),
        max((x + w) * ancho, px),
        max((y + h) * alto, py),
    )


def captura(t: _Tramo, _: list) -> str:
    """La página en un marco de navegador: sube el scroll, se acerca, el cursor llega y hace clic."""
    c = t.captura
    if c is None:  # el montaje ya cambia estas escenas por un titular; esto es solo una red
        return _rotulo(t)
    e = t.escena
    alto_pagina = PAG_ANCHO * c.alto / c.ancho
    clic = t.momento(e.momento) if e.momento.strip() else None
    t_clic = t.tope(clic[0] if clic else t.inicio + (t.fin - t.inicio) * 0.55)
    t_ini = t.inicio + 0.25
    t_clic = min(
        max(t_clic, t_ini + 1.0), t.fin - 0.8
    )  # al cursor le hace falta tiempo para llegar
    marca = ""
    if c.marca:
        x, y, w, h = c.marca
        marca = (
            f'<i class="nav-marca" style="left:{x * PAG_ANCHO:.1f}px;top:{y * alto_pagina:.1f}px;'
            f'width:{w * PAG_ANCHO:.1f}px;height:{h * alto_pagina:.1f}px"></i>'
        )
    flecha = (
        '<svg class="nav-cur" viewBox="0 0 24 24" width="56" height="56"><path d="M3 2l7.5 19 2.7-8 '
        '8-2.7z" fill="#170b2b" stroke="#fff" stroke-width="1.6" stroke-linejoin="round"/></svg>'
    )
    x0, y0, x1, y1 = _objetivo(c, PAG_ANCHO, alto_pagina)
    datos = (
        f' data-w="{PAG_ANCHO}" data-h="{alto_pagina:.1f}" data-t0="{t_ini:.2f}" '
        f'data-clic="{t_clic:.2f}" data-cx="{c.clic[0]:.4f}" data-cy="{c.clic[1]:.4f}" '
        f'data-obj="{x0:.1f},{y0:.1f},{x1:.1f},{y1:.1f}"'
    )
    barra = (
        '<div class="nav-barra"><i></i><i></i><i></i>'
        f'<span class="nav-url">{escape(url_visible(e.url, LARGO_URL_BARRA))}</span></div>'
    )
    vista = (
        f'<div class="nav-vista" style="height:var(--vista)"><div class="nav-pag" '
        f'style="width:{PAG_ANCHO}px;height:{alto_pagina:.1f}px">'
        f'<img src="{c.data_uri()}" alt="">{marca}</div>{flecha}<i class="nav-onda"></i></div>'
    )
    return (
        _rotulo(t)
        + f'<div class="nav a" style="width:{VISTA_ANCHO}px"{t.en(t.inicio + 0.15)}{datos}>'
        + barra
        + vista
        + "</div>"
    )


def terminal(t: _Tramo, _: list) -> str:
    """Una ventana de terminal con las líneas del guion escritas con color de sintaxis."""
    elementos, momentos = t.escena.elementos, t.elementos()
    lineas = []
    for i, (el, (m, _)) in enumerate(zip(elementos, momentos, strict=True)):
        m = t.tope(m)
        siguiente = t.tope(momentos[i + 1][0]) if i + 1 < len(momentos) else t.fin
        es_orden = el.texto.startswith(("$ ", "> "))
        pide = len(el.texto) / CHARS_POR_SEGUNDO if es_orden else SALIDA_SEGUNDOS
        dur = max(0.25, min(pide, siguiente - m - 0.15))
        cuerpo, _ = html_linea(el.texto)
        lineas.append(
            f'<div class="tec a"{t.en(m, "texto")} data-dur="{dur:.2f}" '
            f'data-sig="{min(siguiente, t.fin):.2f}">{cuerpo}<i class="cur"></i></div>'
        )
    titulo = escape(t.herramienta or "Terminal")
    cabecera = f'<div class="tw-cab"><i></i><i></i><i></i><span>{titulo}</span></div>'
    marco = f'<div class="term tw a"{t.en(momentos[0][0] - 0.3)}>{cabecera}{"".join(lineas)}</div>'
    return _rotulo(t) + _titular(t, " menor") + marco


ESCENAS = {"captura": captura, "terminal": terminal}
