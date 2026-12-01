"""Capturas reales de páginas web para las escenas «captura» del reel animado.

Se hace una sola captura por página y señal (URL, texto del clic y texto marcado) y se guarda en la
carpeta de la ejecución junto a un JSON con las posiciones: al repetir el reel no se vuelve a la red.
"""

import base64
import hashlib
import json
import logging
import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import Error as ErrorPlaywright
from playwright.sync_api import sync_playwright

from fabrica.estaciones.reel import Escena, TextoReel

log = logging.getLogger("fabrica.reel")

VISTA_ANCHO, VISTA_ALTO, ESCALA = 760, 1500, 1.5  # una página de móvil: el texto se lee en el reel
ESPERA_CARGA_MS = 25_000
ESPERA_RED_MS = 6_000
ESPERA_ACCION_MS = 10_000  # captura y medición de cajas: nunca esperan sin límite
RECHAZO_COOKIES = re.compile(
    r"rechaz|reject|decline|deny|solo (las )?(necesarias|esenciales)|only (necessary|essential)|"
    r"continuar sin aceptar|necesarias",
    re.IGNORECASE,
)


class ErrorCaptura(Exception):
    """La página no se pudo capturar; la escena cae a otro tipo y el reel sale igual."""


@dataclass(frozen=True)
class Captura:
    ruta: Path
    ancho: int  # px de la imagen
    alto: int
    clic: tuple[float, float]  # punto del clic, normalizado de 0 a 1 sobre la imagen
    marca: tuple[float, float, float, float] | None  # x, y, ancho, alto normalizados

    def data_uri(self) -> str:
        return "data:image/jpeg;base64," + base64.b64encode(self.ruta.read_bytes()).decode()


def url_valida(url: str) -> bool:
    p = urlparse(url.strip())
    return p.scheme in ("http", "https") and bool(p.netloc)


def url_visible(url: str, limite: int = 52) -> str:
    """La URL como se lee en la barra del navegador: sin esquema ni «www.» y, si es larga, recortada por el final."""
    texto = re.sub(r"^https?://(www\.)?", "", url.strip()).rstrip("/")
    if len(texto) > limite:
        texto = texto[: limite - 1].rstrip("/-.") + "…"
    return texto


def _clave(url: str, clic: str, marca: str) -> str:
    datos = f"{url}\n{clic}\n{marca}\n{VISTA_ANCHO}x{VISTA_ALTO}@{ESCALA}"
    return hashlib.sha256(datos.encode()).hexdigest()[:16]


def _rechazar_cookies(page) -> None:
    """Si sale un aviso de cookies, pulsa su botón de rechazar; si no hay, no hace nada."""
    try:
        boton = page.get_by_role("button", name=RECHAZO_COOKIES).first
        if boton.count() and boton.is_visible():
            boton.click(timeout=1500)
            page.wait_for_timeout(500)
    except ErrorPlaywright as e:  # el aviso es opcional: nunca debe costar la captura
        log.info("No se pudo rechazar el aviso de cookies: %s", e)


def _caja(page, texto: str) -> tuple[float, float, float, float] | None:
    """Caja (en px de la vista) del primer elemento visible que contiene el texto."""
    if not texto.strip():
        return None
    try:
        el = page.get_by_text(texto.strip(), exact=False).first
        if el.count() and el.is_visible():
            c = el.bounding_box(timeout=ESPERA_ACCION_MS)
            if c and c["width"] > 0 and c["height"] > 0:
                return c["x"], c["y"], c["width"], c["height"]
    except ErrorPlaywright as e:
        log.info("No se encontró «%s» en la página: %s", texto, e)
    return None


def _normaliza(c: tuple[float, float, float, float]) -> tuple[float, float, float, float]:
    x, y, w, h = c
    x0, y0 = max(0.0, x), max(0.0, y)
    return (
        x0 / VISTA_ANCHO,
        y0 / VISTA_ALTO,
        min(w, VISTA_ANCHO - x0) / VISTA_ANCHO,
        min(h, VISTA_ALTO - y0) / VISTA_ALTO,
    )


def capturar(url: str, carpeta: Path, clic: str = "", marca: str = "") -> Captura:
    """Captura la página (una vista de móvil) y localiza el punto del clic y el texto a marcar."""
    if not url_valida(url):
        raise ErrorCaptura(f"La URL «{url}» no es una dirección http(s)")
    carpeta.mkdir(parents=True, exist_ok=True)
    base = carpeta / f"captura-{_clave(url, clic, marca)}"
    imagen, datos = base.with_suffix(".jpg"), base.with_suffix(".json")
    if imagen.is_file() and datos.is_file():
        try:
            d = json.loads(datos.read_text(encoding="utf-8"))
            marca_c = tuple(d["marca"]) if d["marca"] else None
            return Captura(imagen, d["ancho"], d["alto"], tuple(d["clic"]), marca_c)
        except (ValueError, KeyError, TypeError, OSError) as e:
            log.warning(
                "La caché de la captura de %s está dañada (%s); se vuelve a capturar", url, e
            )
            imagen.unlink(missing_ok=True)
            datos.unlink(missing_ok=True)
    try:
        with sync_playwright() as p:
            navegador = p.chromium.launch()
            try:
                page = navegador.new_page(
                    viewport={"width": VISTA_ANCHO, "height": VISTA_ALTO},
                    device_scale_factor=ESCALA,
                )
                page.goto(url, wait_until="domcontentloaded", timeout=ESPERA_CARGA_MS)
                try:
                    page.wait_for_load_state("networkidle", timeout=ESPERA_RED_MS)
                except ErrorPlaywright:  # páginas que nunca callan: se captura lo que haya
                    log.info("La página %s no llegó a quedarse quieta; se captura igualmente", url)
                _rechazar_cookies(page)
                caja_clic = _caja(page, clic)
                caja_marca = _caja(page, marca) or caja_clic
                if caja_clic is None:
                    caja_clic = _caja(page, "h1") or (VISTA_ANCHO * 0.4, VISTA_ALTO * 0.1, 0.0, 0.0)
                    if clic.strip():
                        log.warning("No se encontró «%s» en %s; el clic va al titular", clic, url)
                page.screenshot(path=imagen, type="jpeg", quality=86, timeout=ESPERA_ACCION_MS)
            finally:
                try:
                    navegador.close()
                except Exception:  # no debe tapar el error original de la captura
                    log.warning("No se pudo cerrar el navegador de la captura", exc_info=True)
    except Exception as e:
        imagen.unlink(missing_ok=True)
        raise ErrorCaptura(f"{type(e).__name__}: {str(e).splitlines()[0] if str(e) else ''}") from e
    cx, cy, cw, ch = caja_clic
    punto = ((cx + cw / 2) / VISTA_ANCHO, (cy + ch / 2) / VISTA_ALTO)
    marca_n = _normaliza(caja_marca) if caja_marca and caja_marca[2] > 0 else None
    ancho, alto = round(VISTA_ANCHO * ESCALA), round(VISTA_ALTO * ESCALA)
    datos.write_text(
        json.dumps({"ancho": ancho, "alto": alto, "clic": punto, "marca": marca_n}),
        encoding="utf-8",
    )
    return Captura(imagen, ancho, alto, punto, marca_n)


def capturar_escenas(texto: TextoReel, carpeta: Path) -> tuple[dict[int, Captura], list[str]]:
    """La captura de cada escena «captura» (por posición) y los avisos de las que fallaron."""
    hechas: dict[int, Captura] = {}
    avisos: list[str] = []
    for i, e in enumerate(texto.escenas):
        if e.tipo != "captura":
            continue
        try:
            hechas[i] = capturar(e.url, carpeta, e.clic, e.marca)
        except ErrorCaptura as err:
            aviso = f"La captura de {e.url} falló ({err}); la escena {i + 1} sale como titular"
            log.warning(aviso)
            avisos.append(aviso)
    return hechas, avisos


def sin_capturas_fallidas(texto: TextoReel, hechas: dict[int, Captura]) -> TextoReel:
    """Las escenas «captura» sin imagen pasan a «titular»: el reel no se rompe por una página caída."""
    escenas: list[Escena] = []
    for i, e in enumerate(texto.escenas):
        if e.tipo == "captura" and i not in hechas:
            titular = e.titular or e.rotulo.title() or url_visible(e.url)
            e = e.model_copy(update={"tipo": "titular", "titular": titular, "nota": ""})
        escenas.append(e)
    return texto.model_copy(update={"escenas": escenas})
