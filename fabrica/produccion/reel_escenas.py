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


def _svg(trazos: str) -> str:
    """Un icono Lucide en SVG en línea, con el trazo que la insignia de la mascota le da."""
    return (
        '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" '
        f'stroke-linecap="round" stroke-linejoin="round">{trazos}</svg>'
    )


_ICONO_ALERTA = _svg(
    '<path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3"/>'
    '<path d="M12 9v4"/><path d="M12 17h.01"/>'
)
_ICONO_LISTA = _svg(
    '<path d="M3 12h.01"/><path d="M3 18h.01"/><path d="M3 6h.01"/><path d="M8 12h13"/>'
    '<path d="M8 18h13"/><path d="M8 6h13"/>'
)
_ICONO_PASOS = _svg(
    '<path d="m3 17 2 2 4-4"/><path d="m3 7 2 2 4-4"/><path d="M13 6h8"/><path d="M13 12h8"/>'
    '<path d="M13 18h8"/>'
)
_ICONO_CHECK = _svg('<path d="M20 6 9 17l-5-5"/>')
_ICONO_TERMINAL = _svg('<polyline points="4 17 10 11 4 5"/><line x1="12" x2="20" y1="19" y2="19"/>')
# Icono de la insignia de la mascota por tipo de escena; la interfaz usa el de su variante.
_ICONOS_ESCENA = {
    "gancho": _ICONO_ALERTA,
    "titular": _svg(
        '<path d="M15 14c.2-1 .7-1.7 1.5-2.5 1-.9 1.5-2.2 1.5-3.5A6 6 0 0 0 6 8c0 1 .2 2.2 '
        '1.5 3.5.7.7 1.3 1.5 1.5 2.5"/><path d="M9 18h6"/><path d="M10 22h4"/>'
    ),
    "lista": _ICONO_LISTA,
    "tarjetas": _svg(
        '<rect width="7" height="7" x="3" y="3" rx="1"/><rect width="7" height="7" x="14" y="3" rx="1"/>'
        '<rect width="7" height="7" x="14" y="14" rx="1"/><rect width="7" height="7" x="3" y="14" rx="1"/>'
    ),
    "pasos": _ICONO_PASOS,
    "cifra": _svg(
        '<polyline points="22 7 13.5 15.5 8.5 10.5 2 17"/><polyline points="16 7 22 7 22 13"/>'
    ),
    "nombres": _svg(
        '<path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/>'
        '<path d="M22 21v-2a4 4 0 0 0-3-3.87"/><path d="M16 3.13a4 4 0 0 1 0 7.75"/>'
    ),
    "cierre": _ICONO_CHECK,
    "captura": _svg(
        '<circle cx="12" cy="12" r="10"/><path d="M12 2a14.5 14.5 0 0 0 0 20 14.5 14.5 0 0 0 0-20"/>'
        '<path d="M2 12h20"/>'
    ),
    "terminal": _ICONO_TERMINAL,
}
_ICONOS_UI = {
    "calendario": _svg(
        '<path d="M8 2v4"/><path d="M16 2v4"/><rect width="18" height="18" x="3" y="4" rx="2"/>'
        '<path d="M3 10h18"/>'
    ),
    "panel": _svg(
        '<path d="M3 3v16a2 2 0 0 0 2 2h16"/><path d="M18 17V9"/><path d="M13 17V5"/>'
        '<path d="M8 17v-3"/>'
    ),
    "terminal": _ICONO_TERMINAL,
    "chat": _svg('<path d="M7.9 20A9 9 0 1 0 4 16.1L2 22Z"/>'),
}


def icono_de(escena) -> str:
    """El icono Lucide de la insignia de la mascota para esta escena."""
    if escena.tipo == "interfaz":
        return _ICONOS_UI.get(escena.ui, _ICONO_LISTA)
    return _ICONOS_ESCENA.get(escena.tipo, _ICONO_LISTA)


def _limpio(texto: str) -> str:
    """El modelo a veces numera o marca los elementos; la plantilla ya pone su número o su visto."""
    return escape(sin_marca(texto))


def _resalta(texto: str) -> str:
    return re.sub(r"\*(.+?)\*", r'<span class="mg">\1</span>', escape(texto))


def _rotulo(t: _Tramo, clase: str = "") -> str:
    if not t.escena.rotulo:
        return ""
    return f'<div class="kick a{clase}"{t.en(t.inicio + 0.05)}>{escape(t.escena.rotulo)}</div>'


def _dos_lineas(texto: str) -> str:
    """El titular en dos líneas equilibradas; la segunda lleva el degradado violeta a naranja."""
    marcado = re.sub(r"\*(.+?)\*", lambda m: " ".join(f"*{w}*" for w in m.group(1).split()), texto)
    palabras = marcado.split()
    cortes = range(len(palabras))
    corte = min(
        cortes,
        key=lambda i: abs(len(" ".join(palabras[:i])) - len(" ".join(palabras[i:]))),
        default=0,
    )
    primera = _resalta(" ".join(palabras[:corte]))
    segunda = escape(" ".join(palabras[corte:]).replace("*", ""))
    return (primera + "<br>" if primera else "") + f'<span class="grad">{segunda}</span>'


def _titular(t: _Tramo, clase: str = "") -> str:
    if not t.escena.titular:
        return ""
    return f'<h2 class="a{clase}"{t.en(t.inicio + 0.15)}>{_dos_lineas(t.escena.titular)}</h2>'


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
    html = _rotulo(t) + f'<h2 class="a"{t.en(t_titular)}>{_dos_lineas(e.titular)}</h2>'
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


_CIFRA = re.compile(r"^(?P<pre>[^\d]*?)(?P<num>\d[\d.,]*)(?P<suf>.*)$")
CIFRA_SEGUNDOS = 1.6  # lo que tarda el contador en llegar a la cifra


def _valor_cifra(num: str) -> tuple[float, int, bool]:
    """Valor, decimales y si lleva puntos de millares de una cifra escrita como «1.200» o «3,5»."""
    if "," in num:
        decimales = len(num.rsplit(",", 1)[1])
        return float(num.replace(".", "").replace(",", ".")), decimales, "." in num
    partes = num.split(".")
    if len(partes) > 1 and all(len(p) == 3 for p in partes[1:]):
        return float("".join(partes)), 0, True
    return float(num), len(partes[1]) if len(partes) > 1 else 0, False


def _cifra(t: _Tramo, _: list) -> str:
    """La cifra cuenta desde cero hasta su valor y, si el guion da un porcentaje, la barra se llena."""
    e = t.escena
    cifra = e.titular.replace("*", "")
    m = t.momento(cifra)
    t_cifra = m[0] if m else t.inicio + 0.8
    partes = _CIFRA.match(cifra.strip())
    atributos = ""
    barra = e.barra
    if partes:
        try:
            valor, decimales, millares = _valor_cifra(partes["num"].rstrip(".,"))
        except ValueError:
            valor = None
        if valor is not None:
            atributos = (
                f' data-n="{valor}" data-dec="{decimales}" data-miles="{int(millares)}" '
                f'data-pre="{escape(partes["pre"], quote=True)}" '
                f'data-suf="{escape(partes["suf"], quote=True)}" data-d="{CIFRA_SEGUNDOS}"'
            )
            if not barra and partes["suf"].strip().startswith("%") and 0 < valor <= 100:
                barra = round(valor)
    html = _rotulo(t) + f'<div class="num a"{t.en(t_cifra, "pop")}{atributos}>{escape(cifra)}</div>'
    if barra:
        html += (
            f'<div class="cbarra a"{t.en(t_cifra + 0.1)}><i data-barra="{barra}" '
            f'data-in="{t.tope(t_cifra + 0.1):.2f}" data-d="{CIFRA_SEGUNDOS}"></i></div>'
        )
    if e.nota:
        html += f'<h2 class="a"{t.en(t_cifra + 0.25)}>{_resalta(e.nota)}</h2>'
    return html


def _nombres(t: _Tramo, _: list) -> str:
    chips = "".join(
        f'<div class="chip a"{t.en(m, "pop")}>{_limpio(el.texto)}</div>'
        for el, (m, _) in zip(t.escena.elementos, t.elementos(), strict=True)
    )
    return _rotulo(t) + _titular(t) + f'<div class="chips">{chips}</div>'


def _columna(t: _Tramo, titulo: str, frases: list[str], tono: str) -> str:
    if not frases:
        return ""
    m = t.momento(" ".join(frases[0].split()[:2]))
    instante = m[0] if m else t.inicio + 0.4
    items = "".join(f"<li>{escape(f)}</li>" for f in frases)
    return (
        f'<div class="col {tono} a"{t.en(instante, "izq")}><h3>{titulo}</h3><ul>{items}</ul></div>'
    )


def _filtro(t: _Tramo) -> str:
    e = t.escena
    cols = _columna(t, "Es para ti", e.para_ti, "ok") + _columna(
        t, "No es para ti", e.no_para_ti, "no"
    )
    return f'<div class="cols">{cols}</div>'


def _cierre(t: _Tramo, _: list) -> str:
    def al_decir(fragmento: str, defecto: float) -> float:
        for p in t.palabras:
            if fragmento in clave(p.texto):
                return max(t.inicio, p.inicio - ANTICIPO)
        return defecto

    t_web = al_decir(clave(marca.WEB), t.inicio + 2.5)
    e = t.escena
    logo = f'<img class="a"{t.en(t.inicio + 0.05, "pop")} src="{_logo()}">'
    if e.para_ti or e.no_para_ti:
        cabecera = logo + _filtro(t)
        if e.sello:
            cabecera += f'<div class="sello a"{t.en(t_web - 0.4, "sello")}>{escape(e.sello)}</div>'
    else:
        cabecera = (
            logo + f'<h2 class="a menor"{t.en(t.inicio + 0.3)}>Más trucos y guías<br>para usar '
            '<span class="mg">Claude</span></h2>'
        )
    return (
        cabecera + f'<div class="url a"{t.en(t_web, "pop")}>{marca.WEB}</div>'
        f'<div class="disc a"{t.en(al_decir("discord", t_web + 1.1))}>'
        "Únete a la comunidad en Discord</div>"
    )


def _confeti(desde: float, t: _Tramo) -> str:
    """Papelitos en posiciones fijas por índice: el mismo reel se pinta siempre igual."""
    colores = ("#7c3aed", "#ff7a18", "#ff008c", "#0f9d63")
    return "".join(
        f'<i class="conf a"{t.en(desde + i * 0.01, "cae")} '
        f'style="left:{(i * 37) % 94 + 2}%;background:{colores[i % 4]};'
        f'--giro:{(i * 53) % 90 - 45}deg"></i>'
        for i in range(16)
    )


def _ui_calendario(t: _Tramo, momentos: list) -> str:
    filas = "".join(
        f'<div class="ev a"{t.en(m, "izq")}><b></b><span>{_limpio(el.texto)}</span></div>'
        for el, (m, _) in zip(t.escena.elementos, momentos, strict=True)
    )
    return f'<div class="ui-tit">Calendario</div>{filas}{_confeti(momentos[-1][0] + 0.3, t)}'


def _ui_panel(t: _Tramo, momentos: list) -> str:
    alturas = (38, 55, 47, 72, 63, 90)
    barras = "".join(
        f'<i class="a"{t.en(momentos[0][0] - 0.2 + k * 0.03, "crece")} style="height:{h}%"></i>'
        for k, h in enumerate(alturas)
    )
    filas = "".join(
        f'<div class="ev a"{t.en(m, "izq")}><b></b><span>{_limpio(el.texto)}</span></div>'
        for el, (m, _) in zip(t.escena.elementos, momentos, strict=True)
    )
    return f'<div class="ui-tit">Panel</div><div class="bars">{barras}</div>{filas}'


def _ui_terminal(t: _Tramo, momentos: list) -> str:
    orden = escape(t.herramienta or "claude")
    lineas = f'<div class="l a"{t.en(momentos[0][0] - 0.15, "escribe")}><span class="p">$</span> {orden}</div>'
    lineas += "".join(
        f'<div class="l a"{t.en(m, "escribe")}><span class="p">&gt;</span> {_limpio(el.texto)}</div>'
        for el, (m, _) in zip(t.escena.elementos, momentos, strict=True)
    )
    return lineas


def _ui_chat(t: _Tramo, momentos: list) -> str:
    return "".join(
        f'<div class="bub {"yo" if i % 2 == 0 else "ia"} a"{t.en(m, "pop")}>{_limpio(el.texto)}</div>'
        for i, (el, (m, _)) in enumerate(zip(t.escena.elementos, momentos, strict=True))
    )


_UI = {
    "calendario": ("ui", _ui_calendario),
    "panel": ("ui", _ui_panel),
    "terminal": ("term", _ui_terminal),
    "chat": ("chat", _ui_chat),
}


def _interfaz(t: _Tramo, _: list) -> str:
    """Una pantalla de la herramienta (calendario, panel, terminal o chat) que se va llenando con la voz."""
    clase, pinta = _UI[t.escena.ui]
    momentos = t.elementos()
    herr = (
        f'<div class="herr a"{t.en(t.inicio + 0.4, "pop")}>{escape(t.herramienta)}</div>'
        if t.herramienta
        else ""
    )
    marco = f'<div class="{clase} a"{t.en(momentos[0][0] - 0.25)}>{pinta(t, momentos)}</div>'
    return _rotulo(t) + _titular(t, " menor") + herr + marco


_ESCENAS = {
    "gancho": _gancho,
    "titular": _escena_titular,
    "lista": _lista,
    "tarjetas": _tarjetas,
    "pasos": _pasos,
    "cifra": _cifra,
    "nombres": _nombres,
    "interfaz": _interfaz,
    "cierre": _cierre,
}
_CENTRADAS = {"cifra": " centro", "cierre": " centro cierre"}
