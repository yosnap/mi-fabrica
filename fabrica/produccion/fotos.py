"""Fotos de Paulo para las miniaturas: catálogo con permisos, recorte de fondo y encuadre de busto.

Solo se usan las fotos con `usar: true` en `catalogo.json`; las demás nunca se tocan.
"""

import hashlib
import json
from pathlib import Path

from PIL import Image

from fabrica.settings import cargar

BUSTO = 0.70  # fracción superior de la figura que se conserva: cabeza y pecho
PROPORCION_MAX = (
    1.1  # ancho máximo respecto al alto: evita fotos anchas donde la cara queda pequeña
)


def _catalogo(carpeta: Path) -> list[dict]:
    return [f for f in json.loads((carpeta / "catalogo.json").read_text())["fotos"] if f["usar"]]


def expresiones_disponibles(carpeta: Path | None = None) -> list[str]:
    """Etiquetas de expresión que existen entre las fotos permitidas, sin repetir."""
    carpeta = carpeta or cargar().fotos_dir
    visto: dict[str, None] = {}
    for f in _catalogo(carpeta):
        visto.setdefault(f["expresion"].split(",")[0].strip(), None)
    return list(visto)


def elegir(expresion: str, semilla: str, carpeta: Path | None = None) -> dict:
    """Foto permitida que encaja con la expresión; con varias, rota según la semilla (la corrida)."""
    carpeta = carpeta or cargar().fotos_dir
    todas = _catalogo(carpeta)
    candidatas = [f for f in todas if f["expresion"].lower().startswith(expresion.lower())] or todas
    indice = int(hashlib.sha256(semilla.encode()).hexdigest(), 16) % len(candidatas)
    return candidatas[indice]


def _tiene_transparencia(im: Image.Image) -> bool:
    return im.mode == "RGBA" and im.getchannel("A").getextrema()[0] < 250


def recorte_busto(foto: Path, destino: Path) -> Path:
    """PNG con fondo transparente y encuadre de busto. Se cachea en `destino`."""
    if destino.exists():
        return destino
    im = Image.open(foto)
    if not _tiene_transparencia(im):
        from rembg import new_session, remove  # pesado: solo si hace falta recortar

        im = remove(im.convert("RGB"), session=new_session("u2net_human_seg"))
    caja = im.getchannel("A").point(lambda v: 255 if v > 24 else 0).getbbox()
    if caja is None:
        raise RuntimeError(f"No se detectó ninguna figura en {foto.name}")
    izq, arriba, der, abajo = caja
    alto = int((abajo - arriba) * BUSTO)
    ancho_max = int(alto * PROPORCION_MAX)
    if der - izq > ancho_max:  # se recorta por los lados, centrado en la figura
        centro = (izq + der) // 2
        izq = centro - ancho_max // 2
        der = izq + ancho_max
    im = im.crop((izq, arriba, der, arriba + alto))
    destino.parent.mkdir(parents=True, exist_ok=True)
    im.save(destino)
    return destino


def foto_para(expresion: str, semilla: str, carpeta: Path | None = None) -> Path:
    """Recorte de busto listo para componer con la expresión pedida."""
    carpeta = carpeta or cargar().fotos_dir
    f = elegir(expresion, semilla, carpeta)
    origen = carpeta / f["archivo"]
    return recorte_busto(origen, carpeta / "recortes" / f"{origen.stem}.png")
