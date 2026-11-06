"""Pasos de la edición automática del vídeo largo.

Cada función hace una cosa y se puede repetir: el flujo de DBOS las llama una a una, y si el servicio
se reinicia a media edición retoma desde la última que no terminó. El trabajo de edición lo hace la skill
`directos-codeia` (ver `skill.py`); aquí solo se decide qué pedirle y se escriben el mapa, la ficha y la
miniatura con ayuda del modelo.
"""

import json
import re
import shutil
import subprocess
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from PIL import Image

from fabrica.estaciones.miniatura import redactar_miniaturas
from fabrica.llm.clientes import ClienteLLM
from fabrica.produccion.fotos import expresiones_disponibles, foto_para
from fabrica.produccion.miniatura_png import ESTILOS
from fabrica.produccion.miniatura_png import renderizar as renderizar_miniatura
from fabrica.settings import Settings
from fabrica.video_largo.ficha import Ficha, escribir_ficha, redactar_ficha
from fabrica.video_largo.mapa import escribir_mapa, generar_mapa
from fabrica.video_largo.sensibles import resumen_sensibles
from fabrica.video_largo.skill import lanzar

# YouTube rechaza carátulas de más de 2 MB: un PNG a 1280x720 suele pasarse, un JPG no.
MINIATURA_MAX_BYTES = 2_000_000
PALABRAS_DUDOSAS_MAX = 8


@dataclass
class Resultado:
    titulo: str
    url: str
    duracion_s: float
    destino: Path
    sensibles: str
    dudosas: list[str]


def carpeta_trabajo(video: Path) -> Path:
    """Donde la skill trabaja un vídeo que no se llama `video*.mp4`: una subcarpeta con su nombre."""
    return video.parent / video.stem


def nombre_de(video: Path) -> str:
    """«<título> <fecha>», que es el nombre del proyecto y de los ficheros que genera la skill."""
    titulo = re.sub(r"[\s_]+", " ", re.sub(r"[/\\:]", " ", video.stem)).strip()
    return f"{titulo} {datetime.fromtimestamp(video.stat().st_mtime):%Y-%m-%d}"


def destino_de(ajustes: Settings, video: Path) -> Path:
    return ajustes.video_largo_dir / "publicados" / nombre_de(video)


def duracion(ruta: Path) -> float:
    r = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(ruta)],
        capture_output=True,
        text=True,
        check=False,
    )
    try:
        return float(r.stdout)
    except ValueError:
        return 0.0


def preparar(ajustes: Settings, video: Path) -> None:
    carpeta = carpeta_trabajo(video)
    if (carpeta / "analisis" / "estado.json").exists():
        return  # ya preparado: reintento tras un reinicio
    lanzar(ajustes.directos_skill_dir, "preparar", str(video), "--nombre", nombre_de(video))


def paso(ajustes: Settings, video: Path, nombre: str) -> None:
    lanzar(ajustes.directos_skill_dir, nombre, "--dir", str(carpeta_trabajo(video)))


def crear_mapa(ajustes: Settings, llm: ClienteLLM, modelo: str, video: Path) -> None:
    carpeta = carpeta_trabajo(video)
    texto = (carpeta / "analisis" / "transcripcion-con-tiempos.txt").read_text(encoding="utf-8")
    mapa = generar_mapa(llm, modelo, texto, duracion(video))
    escribir_mapa(mapa, carpeta / "analisis" / "mapa.json")


def crear_ficha(ajustes: Settings, llm: ClienteLLM, modelo: str, video: Path) -> Ficha:
    carpeta = carpeta_trabajo(video)
    capitulos = (carpeta / "capitulos-youtube.txt").read_text(encoding="utf-8")
    corregida = carpeta / "transcripcion-corregida.txt"
    muestra = corregida.read_text(encoding="utf-8")[:5000] if corregida.exists() else ""
    ficha = redactar_ficha(llm, modelo, capitulos, muestra)
    escribir_ficha(ficha, capitulos, carpeta)
    return ficha


def crear_miniatura(
    ajustes: Settings, llm: ClienteLLM, modelo: str, video: Path, ficha: Ficha
) -> Path:
    """Una miniatura con el título del vídeo (variante A), en JPG bajo el límite de YouTube."""
    carpeta = carpeta_trabajo(video)
    miniaturas = redactar_miniaturas(
        llm, modelo, ficha.titulo, ficha.resumen, expresiones_disponibles(ajustes.fotos_dir)
    )
    variante = miniaturas.a
    foto = foto_para(variante.expresion, nombre_de(video), ajustes.fotos_dir)
    png = renderizar_miniatura(variante, foto, ESTILOS[0], carpeta / "miniatura.png")
    jpg = carpeta / "miniatura.jpg"
    with Image.open(png) as img:
        for calidad in (92, 85, 75, 60):
            img.convert("RGB").save(jpg, quality=calidad)
            if jpg.stat().st_size < MINIATURA_MAX_BYTES:
                break
    return jpg


def publicar(ajustes: Settings, video: Path, titulo: str, miniatura: Path | None) -> Resultado:
    """Sube el MP4 a YouTube como privado, archiva todo en `publicados/` y devuelve el resumen."""
    carpeta, destino, nombre = carpeta_trabajo(video), destino_de(ajustes, video), nombre_de(video)
    args = ["publicar", str(destino), "--plataforma", "youtube", "--titulo", titulo]
    args += ["--privacidad", "private", "--dir", str(carpeta)]
    if miniatura is not None:
        args += ["--miniatura", str(miniatura)]
    lanzar(ajustes.directos_skill_dir, *args)
    estado = json.loads((destino / "analisis" / "estado.json").read_text(encoding="utf-8"))
    url = estado["publicado"]["url"]
    shutil.move(str(video), str(destino / video.name))  # el original sale de la carpeta vigilada
    final = destino / f"{nombre} - sin silencios.mp4"
    return Resultado(
        titulo=titulo,
        url=url,
        duracion_s=duracion(final),
        destino=destino,
        sensibles=resumen_sensibles(destino / "analisis" / "sensibles.tsv"),
        dudosas=palabras_dudosas(destino / "analisis" / "glosario.tsv"),
    )


def palabras_dudosas(tsv: Path) -> list[str]:
    """Las primeras formas que se parecen a un término del glosario sin serlo, para que las revises."""
    if not tsv.exists():
        return []
    filas = [l.split("\t") for l in tsv.read_text(encoding="utf-8").splitlines()[1:] if l.strip()]
    return [f"«{f[0]}» → {f[2]}" for f in filas[:PALABRAS_DUDOSAS_MAX] if len(f) >= 3]


def aviso(r: Resultado) -> str:
    minutos = round(r.duracion_s / 60)
    lineas = [
        f"Vídeo largo editado: {r.titulo}",
        f"Duración: {minutos} min. Subido a YouTube como privado:",
        r.url,
    ]
    if r.sensibles:
        lineas.append(
            f"Datos sensibles detectados (los secretos de pantalla se han cortado): {r.sensibles}"
        )
    if r.dudosas:
        lineas.append("Palabras del glosario por revisar: " + "; ".join(r.dudosas))
    lineas.append(f"Archivado en {r.destino}. Revísalo en YouTube y publícalo tú.")
    return "\n".join(lineas)
