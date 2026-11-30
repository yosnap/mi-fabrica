"""Escenas del reel animado: el HTML de cada tipo de escena, con sus elementos sincronizados con la voz."""

import base64
import re
from html import escape

from fabrica import marca
from fabrica.estaciones.reel import clave
from fabrica.produccion.reel_tramos import ANTICIPO, _Tramo
from fabrica.produccion.visuales import sin_marca


def _logo() -> str:
    return "data:image/png;base64," + base64.b64encode(marca.LOGO.read_bytes()).decode()


def _limpio(texto: str) -> str:
    """El modelo a veces numera o marca los elementos; la plantilla ya pone su número o su visto."""
    return escape(sin_marca(texto))


def _resalta(texto: str) -> str:
    return re.sub(r"\*(.+?)\*", r'<span class="mg">\1</span>', escape(texto))


def _rotulo(t: _Tramo, clase: str = "") -> str:
    if not t.escena.rotulo:
        return ""
    return f'<div class="kick a{clase}"{t.en(t.inicio + 0.05)}>{escape(t.escena.rotulo)}</div>'


def _titular(t: _Tramo, clase: str = "") -> str:
    if not t.escena.titular:
        return ""
    return f'<h2 class="a{clase}"{t.en(t.inicio + 0.15)}>{_resalta(t.escena.titular)}</h2>'


def _gancho(t: _Tramo, _: list) -> str:
    ultima = len(t.palabras) - 1
    spans = " ".join(
        f'<span class="pal a{" mg" if i == ultima else ""}"{t.en(max(0.0, p.inicio - 0.08), "pal")}>'
        f"{escape(p.texto)}</span>"
        for i, p in enumerate(t.palabras)
    )
    return f"<h1>{spans}</h1>"


def _escena_titular(t: _Tramo, _: list) -> str:
    e = t.escena
    primera = e.titular.replace("*", "").split()[:1]
    m = t.momento(" ".join(primera)) if primera else None
    t_titular = m[0] if m else t.inicio + 0.3
    html = _rotulo(t) + f'<h2 class="a"{t.en(t_titular)}>{_resalta(e.titular)}</h2>'
    if e.nota:
        m = t.momento(" ".join(e.nota.split()[:2]))
        t_nota = m[0] if m and m[0] > t_titular else t_titular + 1.1
        html += f'<h2 class="a menor mg"{t.en(t_nota)}>{escape(e.nota)}</h2>'
    return html


def _lista(t: _Tramo, _: list) -> str:
    momentos = t.elementos()
    filas = "".join(
        f'<div class="fila a"{t.en(m, "izq")}><div class="tic" data-tic="{t.tope(m + 0.6):.2f}"></div>'
        f"<div>{_limpio(el.texto)}</div></div>"
        for el, (m, _) in zip(t.escena.elementos, momentos, strict=True)
    )
    carta = f'<div class="carta a"{t.en(momentos[0][0] - 0.25)}>{filas}</div>'
    return _rotulo(t) + _titular(t) + carta


def _tarjetas(t: _Tramo, _: list) -> str:
    html = _rotulo(t) + _titular(t, " menor")
    for el, (m, pos) in zip(t.escena.elementos, t.elementos(), strict=True):
        detalle = t.momento(el.detalle, pos) if el.detalle else None
        t_detalle = detalle[0] if detalle else m + 1.2
        etiqueta = t.momento(el.etiqueta, detalle[1] if detalle else pos)
        t_etiqueta = etiqueta[0] if etiqueta and etiqueta[0] > t_detalle else t_detalle + 1.0
        tono = "ok" if el.positivo else "no"
        html += (
            f'<div class="carta a"{t.en(m, "izq")}><div class="q">{_resalta(el.texto)}</div>'
            f'<div class="resp a"{t.en(t_detalle)}>'
            + (f"<span>{escape(el.detalle)}</span>" if el.detalle else "")
            + '<span class="flecha">→</span>'
            f'<span class="pill {tono} a"{t.en(t_etiqueta, "pop")}>'
            f"{escape(el.etiqueta)}</span></div></div>"
        )
    return html


def _pasos(t: _Tramo, previos: list) -> str:
    e, momentos = t.escena, t.elementos()
    mini = "".join(f'<i class="{"ok" if ok else "no"}">{n}</i>' for n, ok in previos)
    html = f'<div class="mini a"{t.en(t.inicio + 0.05)}>{mini}</div>' if mini else ""
    html += _rotulo(t, " ok" if all(el.positivo for el in e.elementos) else "")
    for el, (m, _) in zip(e.elementos, momentos, strict=True):
        previos.append((len(previos) + 1, el.positivo))
        html += (
            f'<div class="paso a"{t.en(m, "izq")}><div class="n {"ok" if el.positivo else "no"}">'
            f"{len(previos)}</div><div>{_limpio(el.texto)}</div></div>"
        )
    ultimo, pos = momentos[-1]
    if e.nota:
        m = t.momento(" ".join(e.nota.split()[:2]), pos)
        t_nota = m[0] if m else max(ultimo + 1.2, t.fin - 2.2)
        html += f'<div class="nota a"{t.en(t_nota, "pop")}>{escape(e.nota)}</div>'
    if e.sello:
        t_sello = max(ultimo + 0.8, t.fin - 1.4)
        html += f'<div><div class="sello a"{t.en(t_sello, "sello")}>{escape(e.sello)}</div></div>'
    return html


def _cifra(t: _Tramo, _: list) -> str:
    e = t.escena
    cifra = e.titular.replace("*", "")
    m = t.momento(cifra)
    t_cifra = m[0] if m else t.inicio + 0.8
    html = _rotulo(t) + f'<div class="num a"{t.en(t_cifra, "pop")}>{escape(cifra)}</div>'
    if e.nota:
        html += f'<h2 class="a"{t.en(t_cifra + 0.25)}>{_resalta(e.nota)}</h2>'
    return html


def _nombres(t: _Tramo, _: list) -> str:
    chips = "".join(
        f'<div class="chip a"{t.en(m, "pop")}>{_limpio(el.texto)}</div>'
        for el, (m, _) in zip(t.escena.elementos, t.elementos(), strict=True)
    )
    return _rotulo(t) + _titular(t) + f'<div class="chips">{chips}</div>'


def _cierre(t: _Tramo, _: list) -> str:
    def al_decir(fragmento: str, defecto: float) -> float:
        for p in t.palabras:
            if fragmento in clave(p.texto):
                return max(t.inicio, p.inicio - ANTICIPO)
        return defecto

    t_web = al_decir(clave(marca.WEB), t.inicio + 2.5)
    return (
        f'<img class="a"{t.en(t.inicio + 0.05, "pop")} src="{_logo()}">'
        f'<h2 class="a menor"{t.en(t.inicio + 0.3)}>Más trucos y guías<br>para usar '
        '<span class="mg">Claude</span></h2>'
        f'<div class="url a"{t.en(t_web, "pop")}>{marca.WEB}</div>'
        f'<div class="disc a"{t.en(al_decir("discord", t_web + 1.1))}>'
        "Únete a la comunidad en Discord</div>"
    )


_ESCENAS = {
    "gancho": _gancho,
    "titular": _escena_titular,
    "lista": _lista,
    "tarjetas": _tarjetas,
    "pasos": _pasos,
    "cifra": _cifra,
    "nombres": _nombres,
    "cierre": _cierre,
}
_CENTRADAS = {"cifra": " centro", "cierre": " centro cierre"}
