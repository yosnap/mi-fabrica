"""Fotos de Paulo para las miniaturas: catálogo con permisos y recorte de fondo (sin retoques).

Solo se usan las fotos con `usar: true` en `catalogo.json`; las demás nunca se tocan.
"""

import hashlib
import json
from pathlib import Path

from PIL import Image

from fabrica.settings import cargar

CABEZA_DESDE, CABEZA_HASTA = 0.10, 0.25  # franja vertical de la figura donde se mide la cabeza


def _catalogo(carpeta: Path) -> list[dict]:
    """Fotos permitidas del catálogo. Falla con un mensaje claro si falta o no permite ninguna."""
    ruta = carpeta / "catalogo.json"
    if not ruta.exists():
        raise RuntimeError(f"Falta el catálogo de fotos: {ruta}")
    permitidas = [f for f in json.loads(ruta.read_text())["fotos"] if f["usar"]]
    if not permitidas:
        raise RuntimeError(f"El catálogo {ruta} no tiene ninguna foto con usar: true")
    return permitidas


def _excluidas(foto: dict) -> list[str]:
    """Usos de los que el catálogo aparta una foto; admite una sola cadena escrita a mano."""
    excl = foto.get("excluir_de") or []
    return [excl] if isinstance(excl, str) else list(excl)


def expresiones_disponibles(carpeta: Path | None = None) -> list[str]:
    """Etiquetas de expresión que existen entre las fotos permitidas, sin repetir."""
    carpeta = carpeta or cargar().fotos_dir
    visto: dict[str, None] = {}
    for f in _catalogo(carpeta):
        visto.setdefault(f["expresion"].split(",")[0].strip(), None)
    return list(visto)


def elegir(
    expresion: str, semilla: str, carpeta: Path | None = None, uso: str | None = None
) -> dict:
    """Foto permitida que encaja con la expresión; con varias, rota según la semilla (la corrida).

    Las fotos que el catálogo marca con `"excluir_de": ["carrusel"]` no se usan en ese uso.
    """
    carpeta = carpeta or cargar().fotos_dir
    todas = [f for f in _catalogo(carpeta) if uso is None or uso not in _excluidas(f)]
    if not todas:
        raise RuntimeError(f"Ninguna foto del catálogo sirve para {uso}")
    candidatas = [f for f in todas if f["expresion"].lower().startswith(expresion.lower())] or todas
    indice = int(hashlib.sha256(semilla.encode()).hexdigest(), 16) % len(candidatas)
    return candidatas[indice]


def _tiene_transparencia(im: Image.Image) -> bool:
    return im.mode == "RGBA" and im.getchannel("A").getextrema()[0] < 250


def toca_borde(im: Image.Image) -> bool:
    """True si la figura toca el borde de la foto: brazos o manos ya venían cortados por su encuadre."""
    alfa = im.getchannel("A").point(lambda v: 255 if v > 24 else 0)
    ancho, alto = im.size
    return any(alfa.getpixel((x, y)) for y in range(alto) for x in (0, ancho - 1))


def recorte(foto: Path, destino: Path) -> Path:
    """PNG con fondo transparente, ajustado a la figura completa. Se cachea en `destino`."""
    if destino.exists():
        return destino
    im = Image.open(foto)
    if not _tiene_transparencia(im):
        from rembg import new_session, remove  # pesado: solo si hace falta recortar

        im = remove(im.convert("RGB"), session=new_session("u2net_human_seg"))
    caja = im.getchannel("A").point(lambda v: 255 if v > 24 else 0).getbbox()
    if caja is None:
        raise RuntimeError(f"No se detectó ninguna figura en {foto.name}")
    destino.parent.mkdir(parents=True, exist_ok=True)
    im.crop(caja).save(destino)
    return destino


def ancho_cabeza(im: Image.Image) -> int:
    """Ancho de la cabeza: el máximo de la figura en la franja alta, donde aún no hay hombros ni manos."""
    alfa = im.getchannel("A").point(lambda v: 255 if v > 24 else 0)
    alto = im.height
    mejor = 1
    for y in range(int(alto * CABEZA_DESDE), int(alto * CABEZA_HASTA), 4):
        fila = alfa.crop((0, y, im.width, y + 1)).getbbox()
        if fila:
            mejor = max(mejor, fila[2] - fila[0])
    return mejor


def foto_para(
    expresion: str, semilla: str, carpeta: Path | None = None, uso: str | None = None
) -> Path:
    """Recorte de la figura completa, listo para componer con la expresión pedida."""
    carpeta = carpeta or cargar().fotos_dir
    f = elegir(expresion, semilla, carpeta, uso)
    origen = carpeta / f["archivo"]
    return recorte(origen, carpeta / "recortes" / f"{origen.stem}.png")
