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
from html import escape
from pathlib import Path

from playwright.sync_api import sync_playwright

from fabrica import marca
from fabrica.estaciones.reel import TextoReel
from fabrica.produccion import reel_escenas, reel_pantalla
from fabrica.produccion import zona_segura as zona
from fabrica.produccion.reel_captura import Captura, capturar_escenas, sin_capturas_fallidas
from fabrica.produccion.reel_escenas import _CENTRADAS, _logo, icono_de
from fabrica.produccion.reel_mp4 import (
    _FFMPEG,
    _FFPROBE,
    FPS,
    ErrorMontaje,
    Verificacion,
    verificar,
)
from fabrica.produccion.reel_tramos import tramos
from fabrica.voz.elevenlabs import Palabra

log = logging.getLogger("fabrica.reel")

_ESCENAS = {**reel_escenas._ESCENAS, **reel_pantalla.ESCENAS}

PLANTILLA = Path(__file__).parent / "assets" / "reel-animado.html"
MASCOTA = Path(__file__).parent / "assets" / "mascota.png"  # opcional: sin ella no hay mascota
MASCOTA_ALTO = 220
MASCOTA_HUECO = 20  # aire entre la mascota y los subtítulos
DURACION_MIN, DURACION_MAX = 45.0, 80.0
BARRA_Y = 215
ESCENA_Y = 270
SUBTITULOS_ALTO = 180
ENCOGE_MIN = 0.72  # por debajo el texto de la escena ya no se lee bien en un móvil
MUSICA = (".mp3", ".m4a", ".wav")
VOLUMEN_MUSICA = 0.1
AVATAR_ANCHO, AVATAR_ALTO, AVATAR_RADIO = 360, 480, 36  # el recuadro de «tú a cámara», opcional
AVATAR_HUECO = 20  # aire entre el recuadro y los subtítulos que tiene debajo


def _json(valor: object) -> str:
    """JSON que puede ir dentro de un `<script>`: sin `<`, `>` ni `&` literales."""
    texto = json.dumps(valor, ensure_ascii=False)
    return texto.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")


def _mascota() -> str:
    """El nodo de la mascota con su insignia, o vacío si el PNG no existe."""
    if not MASCOTA.is_file():
        return ""
    datos = base64.b64encode(MASCOTA.read_bytes()).decode()
    return f'<div id="mascota"><img src="data:image/png;base64,{datos}" alt=""><div id="insignia"></div></div>'


def caja_avatar() -> tuple[int, int]:
    """Esquina superior izquierda del recuadro del avatar: abajo a la derecha, sobre los subtítulos."""
    x = zona.ANCHO - zona.MARGEN_DERECHO - AVATAR_ANCHO
    y = zona.ALTO - zona.MARGEN_INFERIOR - SUBTITULOS_ALTO - AVATAR_HUECO - AVATAR_ALTO
    return x, y


def html_reel(
    texto: TextoReel,
    palabras: list[Palabra],
    total: float,
    con_avatar: bool = False,
    capturas: dict[int, Captura] | None = None,
) -> str:
    """La página completa del reel, con los instantes de cada escena y elemento ya calculados.

    Con avatar, las escenas dejan libre el hueco que ocupará el recuadro encima de los subtítulos.
    """
    previos: list[tuple[int, bool]] = []  # pasos ya contados, para seguir la numeración
    lista = tramos(texto, palabras, total, capturas)
    secciones = "\n".join(
        f'<section class="escena{_CENTRADAS.get(t.escena.tipo, "")}" data-de="{t.inicio:.2f}" '
        f'data-a="{t.fin:.2f}"><div class="cont">{_ESCENAS[t.escena.tipo](t, previos)}</div></section>'
        for t in lista
    )
    subtitulos_y = zona.ALTO - zona.MARGEN_INFERIOR - SUBTITULOS_ALTO
    escena_alto = subtitulos_y - 20 - ESCENA_Y
    mascota = _mascota()
    mascota_y = subtitulos_y - MASCOTA_HUECO - MASCOTA_ALTO
    if mascota:  # la mascota ocupa su franja encima de los subtítulos: la escena no la tapa
        escena_alto = mascota_y - 20 - ESCENA_Y
    if con_avatar:
        escena_alto = min(escena_alto, caja_avatar()[1] - AVATAR_HUECO - ESCENA_Y)
    valores = {
        "__ANCHO__": zona.ANCHO,
        "__ALTO__": zona.ALTO,
        "__FUENTE__": marca.FUENTE,
        "__IZQ__": zona.MARGEN_IZQUIERDO,
        "__DER__": zona.MARGEN_DERECHO,
        "__ARRIBA__": BARRA_Y,
        "__ESC_Y__": ESCENA_Y,
        "__ESC_ALTO__": escena_alto,
        "__VISTA_ALTO__": reel_pantalla.alto_vista(escena_alto),
        "__CLASE__": "con-avatar" if con_avatar else "",
        "__SUB_Y__": subtitulos_y,
        "__SUB_ALTO__": SUBTITULOS_ALTO,
        "__LOGO__": _logo(),
        "__PUBLICO__": (
            f'<div id="publico">{escape(texto.publico)}</div>' if texto.publico.strip() else ""
        ),
        "__PUB_ANCHO__": zona.ANCHO - zona.MARGEN_IZQUIERDO - zona.MARGEN_DERECHO - 200,
        "__MASCOTA__": mascota,
        "__MAS_Y__": mascota_y,
        "__MAS_ALTO__": MASCOTA_ALTO,
        "__ICONOS__": _json([icono_de(t.escena) for t in lista]),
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


def _filtro_avatar(entrada: int) -> str:
    """Escala el avatar al recuadro, le redondea las esquinas y lo pone sobre el reel."""
    x, y = caja_avatar()
    r, a, h = AVATAR_RADIO, AVATAR_ANCHO, AVATAR_ALTO
    redondeo = f"255*lte(hypot(max(abs(X-W/2)-({a}/2-{r}),0),max(abs(Y-H/2)-({h}/2-{r}),0)),{r})"
    return (
        f"[{entrada}:v]scale={a}:{h}:force_original_aspect_ratio=increase,crop={a}:{h},"
        f"format=rgba,geq=r='r(X,Y)':g='g(X,Y)':b='b(X,Y)':a='{redondeo}'[av];"
        f"[0:v][av]overlay=x={x}:y={y}:eof_action=repeat[v]"
    )


def _problema_avatar(avatar: Path) -> str | None:
    """Por qué el avatar no sirve (o None si trae pista de vídeo y se puede usar)."""
    if not avatar.is_file():
        return "no existe"
    r = subprocess.run(
        [_FFPROBE, "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=codec_type",
         "-of", "csv=p=0", str(avatar)],
        capture_output=True, text=True, check=False,
    )  # fmt: skip
    if r.returncode != 0 or "video" not in r.stdout:
        return "no tiene pista de vídeo"
    return None


def _ffmpeg(
    cuadros: Path,
    audio: Path,
    destino: Path,
    total: float,
    musica: Path | None,
    avatar: Path | None = None,
) -> subprocess.CompletedProcess[str]:
    cmd = [_FFMPEG, "-y", "-v", "error", "-framerate", str(FPS), "-i", str(cuadros / "%05d.jpg"),
           "-i", str(audio)]  # fmt: skip
    if musica is not None:
        cmd += ["-stream_loop", "-1", "-i", str(musica)]
    sonido = _audio(total, musica)
    if avatar is None:
        video = ["-map", "0:v"]
    else:
        cmd += ["-i", str(avatar)]  # el audio del avatar no se mapea: suena solo la voz
        video = ["-map", "[v]"]
        complejo = _filtro_avatar(3 if musica is not None else 2)
        if "-filter_complex" in sonido:
            i = sonido.index("-filter_complex") + 1
            sonido[i] = f"{complejo};{sonido[i]}"
        else:
            sonido = ["-filter_complex", complejo, *sonido]
    cmd += [*video, *sonido, "-ac", "2", "-t", f"{total:.3f}",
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
    avatar: Path | None = None,
    carpeta: Path | None = None,
) -> Verificacion:
    """Pinta cada fotograma con Chromium y compone el MP4 (H.264 + AAC, 1080x1920, 30 fps).

    Con `avatar` (un vídeo de «tú a cámara») se añade en un recuadro abajo a la derecha; si no
    sirve, el reel sale sin él y se avisa. Las escenas «captura» fotografían su página en
    `carpeta` (con caché); si una no se puede capturar, esa escena sale como titular y se avisa.
    """
    avisos: list[str] = []
    capturas, fallos = capturar_escenas(texto, carpeta) if carpeta is not None else ({}, [])
    if carpeta is None and any(e.tipo == "captura" for e in texto.escenas):
        fallos.append("No hay carpeta donde guardar las capturas; sus escenas salen como titular")
        log.warning(fallos[-1])
    avisos += fallos
    texto = sin_capturas_fallidas(texto, capturas)
    if avatar is not None and (motivo := _problema_avatar(avatar)):
        avisos.append(f"El avatar {avatar.name} {motivo}; el reel sale sin él")
        avatar = None
    html = html_reel(texto, palabras, total, avatar is not None, capturas)
    destino.parent.mkdir(parents=True, exist_ok=True)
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
        r = _ffmpeg(Path(tmp), audio, destino, total, musica, avatar)
        if r.returncode != 0 and avatar is not None:
            avisos.append(f"El avatar {avatar.name} no se pudo montar; el reel sale sin él")
            avatar = None
            r = _ffmpeg(Path(tmp), audio, destino, total, musica)
        if r.returncode != 0 and musica is not None:
            # Una pista dañada no debe costar el reel: se monta solo con la voz.
            avisos.append(f"La música {musica.name} no se pudo mezclar; el reel sale sin ella")
            r = _ffmpeg(Path(tmp), audio, destino, total, None, avatar)
    if r.returncode != 0:
        raise ErrorMontaje(f"ffmpeg falló: {r.stderr.strip()[-500:]}")
    v = verificar(destino, DURACION_MIN, DURACION_MAX)
    for aviso in avisos:
        log.warning(aviso)
    return Verificacion(v.duracion, v.ancho, v.alto, v.con_audio, [*avisos, *v.avisos])
