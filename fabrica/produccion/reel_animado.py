"""Reel animado: una página con las escenas del guion, pintada fotograma a fotograma y montada con la voz.

La página calcula cada fotograma a partir del instante (`pinta(t)`), sin animaciones del navegador, así
que el vídeo sale igual siempre. Cada escena entra con la primera palabra de su tramo y cada elemento
con las palabras que el guion le asigna (`cuando`).
"""

import base64
import hashlib
import json
import logging
import re
import subprocess
import tempfile
from dataclasses import dataclass
from html import escape
from pathlib import Path

from playwright.sync_api import sync_playwright

from fabrica import marca
from fabrica.estaciones.reel import Escena, TextoReel, clave, posicion
from fabrica.produccion import zona_segura as zona
from fabrica.produccion.reel_mp4 import _FFMPEG, FPS, ErrorMontaje, Verificacion, verificar
from fabrica.produccion.visuales import sin_marca
from fabrica.voz.elevenlabs import Palabra

log = logging.getLogger("fabrica.reel")

PLANTILLA = Path(__file__).parent / "assets" / "reel-animado.html"
DURACION_MIN, DURACION_MAX = 45.0, 80.0
ANTICIPO_ESCENA = 0.1  # la escena entra un poco antes de su primera palabra
ANTICIPO = 0.1  # y cada elemento, justo antes de la palabra que lo trae
MARGEN_FINAL = 0.9  # lo último que entra en una escena se ve al menos este tiempo antes del cambio
BARRA_Y = 215
ESCENA_Y = 270
SUBTITULOS_ALTO = 180
ENCOGE_MIN = 0.72  # por debajo el texto de la escena ya no se lee bien en un móvil
MUSICA = (".mp3", ".m4a", ".wav")
VOLUMEN_MUSICA = 0.1


@dataclass(frozen=True)
class _Tramo:
    escena: Escena
    palabras: list[Palabra]
    inicio: float
    fin: float

    def momento(self, frase: str, desde: int = 0) -> tuple[float, int] | None:
        """Instante y posición de la palabra del tramo con la que empieza `frase`."""
        pos = posicion(frase, " ".join(p.texto for p in self.palabras), desde)
        if pos is None:
            return None
        return max(self.inicio, self.palabras[pos].inicio - ANTICIPO), pos

    def tope(self, instante: float) -> float:
        """El instante, dentro de la escena y con tiempo de verse antes de que acabe."""
        return max(self.inicio, min(instante, self.fin - MARGEN_FINAL))

    def en(self, instante: float, fx: str = "") -> str:
        """Atributos de un elemento animado que entra en `instante`."""
        return f' data-in="{self.tope(instante):.2f}"' + (f' data-fx="{fx}"' if fx else "")

    def elementos(self) -> list[tuple[float, int]]:
        """Instante de cada elemento; si su `cuando` no está en la voz, se reparten por la escena."""
        n, desde, antes, salida = len(self.escena.elementos), 0, self.inicio, []
        for i, el in enumerate(self.escena.elementos):
            m = self.momento(el.cuando, desde)
            if m is None:
                # Entre el elemento anterior y el final, dejando sitio a los que faltan.
                instante, pos = antes + (self.fin - antes) / (n - i + 1), desde
            else:
                # Nunca antes que el anterior: los pasos se ven en su orden.
                instante, pos, desde = max(m[0], antes), m[1], m[1] + 1
            salida.append((instante, pos))
            antes = instante
        return salida


def tramos(texto: TextoReel, palabras: list[Palabra], total: float) -> list[_Tramo]:
    cuentas = [len(e.texto.split()) for e in texto.escenas]
    if sum(cuentas) != len(palabras):
        raise ErrorMontaje(
            f"Las escenas suman {sum(cuentas)} palabras y la voz trae {len(palabras)}"
        )
    cortes, indice = [], 0
    for n in cuentas:
        cortes.append((indice, indice + n))
        indice += n
    inicios = [
        0.0 if i == 0 else max(0.0, palabras[a].inicio - ANTICIPO_ESCENA)
        for i, (a, _) in enumerate(cortes)
    ]
    # La última escena no se desvanece: su fin queda más allá del vídeo.
    fines = [*inicios[1:], total + 1]
    return [
        _Tramo(e, palabras[a:b], ini, fin)
        for e, (a, b), ini, fin in zip(texto.escenas, cortes, inicios, fines, strict=True)
    ]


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


def _logo() -> str:
    return "data:image/png;base64," + base64.b64encode(marca.LOGO.read_bytes()).decode()


def _json(valor: object) -> str:
    """JSON que puede ir dentro de un `<script>`: sin `<`, `>` ni `&` literales."""
    texto = json.dumps(valor, ensure_ascii=False)
    return texto.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")


def html_reel(texto: TextoReel, palabras: list[Palabra], total: float) -> str:
    """La página completa del reel, con los instantes de cada escena y elemento ya calculados."""
    previos: list[tuple[int, bool]] = []  # pasos ya contados, para seguir la numeración
    secciones = "\n".join(
        f'<section class="escena{_CENTRADAS.get(t.escena.tipo, "")}" data-de="{t.inicio:.2f}" '
        f'data-a="{t.fin:.2f}"><div class="cont">{_ESCENAS[t.escena.tipo](t, previos)}</div></section>'
        for t in tramos(texto, palabras, total)
    )
    subtitulos_y = zona.ALTO - zona.MARGEN_INFERIOR - SUBTITULOS_ALTO
    valores = {
        "__ANCHO__": zona.ANCHO,
        "__ALTO__": zona.ALTO,
        "__FUENTE__": marca.FUENTE,
        "__IZQ__": zona.MARGEN_IZQUIERDO,
        "__DER__": zona.MARGEN_DERECHO,
        "__ARRIBA__": BARRA_Y,
        "__ESC_Y__": ESCENA_Y,
        "__ESC_ALTO__": subtitulos_y - 20 - ESCENA_Y,
        "__SUB_Y__": subtitulos_y,
        "__SUB_ALTO__": SUBTITULOS_ALTO,
        "__LOGO__": _logo(),
        "__ESCENAS__": secciones,
        "__PALABRAS__": _json([[p.texto, p.inicio, p.fin] for p in palabras]),
        "__DUR__": f"{total:.3f}",
        "__GANCHO__": len(texto.escenas[0].texto.split()) if texto.escenas else 0,
    }
    # Una sola pasada: el texto del guion no se vuelve a mirar por si contuviera un marcador.
    return re.sub(
        r"__[A-Z_]+__", lambda m: str(valores[m.group(0)]), PLANTILLA.read_text(encoding="utf-8")
    )


def musica_para(carpeta: Path, semilla: str) -> Path | None:
    """Una pista de la carpeta de música, siempre la misma para la misma corrida; None si no hay."""
    if not carpeta.is_dir():
        return None
    pistas = sorted(
        p for p in carpeta.iterdir() if p.suffix.lower() in MUSICA and not p.name.startswith(".")
    )
    if not pistas:
        return None
    return pistas[int(hashlib.sha256(semilla.encode()).hexdigest(), 16) % len(pistas)]


def _audio(total: float, musica: Path | None) -> list[str]:
    voz = "loudnorm=I=-16:TP=-1.5:LRA=11,apad"
    if musica is None:
        return ["-map", "1:a", "-af", voz]
    fondo = (
        f"loudnorm=I=-16:TP=-1.5:LRA=11,volume={VOLUMEN_MUSICA},afade=t=in:d=1,"
        f"afade=t=out:st={max(0.0, total - 1.5):.3f}:d=1.5"
    )
    mezcla = f"[1:a]{voz}[voz];[2:a]{fondo}[fondo];[voz][fondo]amix=inputs=2:duration=first:normalize=0[a]"
    return ["-filter_complex", mezcla, "-map", "[a]"]


def _ffmpeg(
    cuadros: Path, audio: Path, destino: Path, total: float, musica: Path | None
) -> subprocess.CompletedProcess[str]:
    cmd = [_FFMPEG, "-y", "-v", "error", "-framerate", str(FPS), "-i", str(cuadros / "%05d.jpg"),
           "-i", str(audio)]  # fmt: skip
    if musica is not None:
        cmd += ["-stream_loop", "-1", "-i", str(musica)]
    cmd += ["-map", "0:v", *_audio(total, musica), "-ac", "2", "-t", f"{total:.3f}",
            "-r", str(FPS), "-c:v", "libx264", "-preset", "medium", "-crf", "18",
            "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart",
            str(destino)]  # fmt: skip
    return subprocess.run(cmd, capture_output=True, text=True, check=False)


def montar_animado(
    texto: TextoReel,
    palabras: list[Palabra],
    audio: Path,
    destino: Path,
    total: float,
    musica: Path | None = None,
) -> Verificacion:
    """Pinta cada fotograma con Chromium y compone el MP4 (H.264 + AAC, 1080x1920, 30 fps)."""
    html = html_reel(texto, palabras, total)
    destino.parent.mkdir(parents=True, exist_ok=True)
    avisos: list[str] = []
    with tempfile.TemporaryDirectory() as tmp:
        with sync_playwright() as p:
            navegador = p.chromium.launch()
            try:
                page = navegador.new_page(viewport={"width": zona.ANCHO, "height": zona.ALTO})
                page.set_content(html, wait_until="load")
                for n, factor in enumerate(page.evaluate("ajusta()"), 1):
                    if factor < ENCOGE_MIN:
                        avisos.append(
                            f"La escena {n} lleva demasiado texto: se ha encogido al {factor:.0%}"
                        )
                for n in range(int(total * FPS)):
                    page.evaluate("t => pinta(t)", n / FPS)
                    page.screenshot(path=Path(tmp) / f"{n:05d}.jpg", type="jpeg", quality=93)
            finally:
                navegador.close()
        r = _ffmpeg(Path(tmp), audio, destino, total, musica)
        if r.returncode != 0 and musica is not None:
            # Una pista dañada no debe costar el reel: se monta solo con la voz.
            avisos.append(f"La música {musica.name} no se pudo mezclar; el reel sale sin ella")
            r = _ffmpeg(Path(tmp), audio, destino, total, None)
    if r.returncode != 0:
        raise ErrorMontaje(f"ffmpeg falló: {r.stderr.strip()[-500:]}")
    v = verificar(destino, DURACION_MIN, DURACION_MAX)
    for aviso in avisos:
        log.warning(aviso)
    return Verificacion(v.duracion, v.ancho, v.alto, v.con_audio, [*avisos, *v.avisos])
