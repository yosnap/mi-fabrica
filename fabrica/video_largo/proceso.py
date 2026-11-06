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


# Pasos que modifican el proyecto de FilmCraft y no son seguros de repetir: capítulos y rótulos duplicados,
# otra intro, otra secuencia. Antes de cada uno se guarda una copia y un reintento parte de ella.
PASOS_CON_COPIA = (
    "silencios",
    "montar",
    "revisar",
    "zoom",
    "intro",
    "subtitulos",
    "cortar-sensibles",
)


@dataclass
class Resultado:
    titulo: str
    url: str
    duracion_s: float
    destino: Path
    sensibles: str
    dudosas: list[str]
    cortes: str = ""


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
    carpeta, nombre = carpeta_trabajo(video), nombre_de(video)
    if (carpeta / "analisis" / "estado.json").exists():
        return  # ya preparado: reintento tras un reinicio
    # Un intento cortado a medias deja el proyecto sin estado y la skill se niega a repetir.
    (carpeta / f"{nombre}.fcproj").unlink(missing_ok=True)
    lanzar(ajustes.directos_skill_dir, "preparar", str(video), "--nombre", nombre)


def paso(ajustes: Settings, video: Path, nombre: str) -> None:
    carpeta = carpeta_trabajo(video)
    if nombre in PASOS_CON_COPIA:
        _preparar_reintento(carpeta, nombre_de(video), nombre)
    lanzar(ajustes.directos_skill_dir, nombre, "--dir", str(carpeta))


def _preparar_reintento(carpeta: Path, proyecto: str, paso_: str) -> None:
    """Primera vez: guarda el estado y el proyecto. Si ya hay copia de este paso, es un reintento y se
    vuelve a ella para no aplicar el paso dos veces sobre un proyecto a medio modificar."""
    analisis = carpeta / "analisis"
    for origen, sufijo in (
        (analisis / "estado.json", "estado.json"),
        (carpeta / f"{proyecto}.fcproj", "proyecto.fcproj"),
    ):
        copia = analisis / f"fabrica-antes-{paso_}-{sufijo}"
        if copia.exists():
            shutil.copy2(copia, origen)
        elif origen.exists():
            shutil.copy2(origen, copia)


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


def _archivado(ajustes: Settings, video: Path) -> Path | None:
    """La carpeta de `publicados/` de un vídeo que ya se subió y archivó, aunque el original ya no esté."""
    base = ajustes.video_largo_dir / "publicados"
    for estado in base.glob("*/analisis/estado.json"):
        carpeta = estado.parent.parent
        if (carpeta / video.name).exists() or carpeta == destino_de(ajustes, video):
            try:
                if json.loads(estado.read_text(encoding="utf-8")).get("publicado", {}).get("url"):
                    return carpeta
            except (OSError, ValueError):
                continue
    return None


def _resultado(destino: Path, titulo: str) -> Resultado:
    estado = json.loads((destino / "analisis" / "estado.json").read_text(encoding="utf-8"))
    final = next(iter(destino.glob("* - sin silencios.mp4")), None)
    return Resultado(
        titulo=titulo,
        url=estado["publicado"]["url"],
        duracion_s=duracion(final) if final else 0.0,
        destino=destino,
        sensibles=resumen_sensibles(destino / "analisis" / "sensibles.tsv"),
        dudosas=palabras_dudosas(destino / "analisis" / "glosario.tsv"),
        cortes=resumen_cortes(destino / "analisis" / "sensibles-cortes.json"),
    )


def publicar(ajustes: Settings, video: Path, titulo: str, miniatura: Path | None) -> Resultado:
    """Sube el MP4 a YouTube como privado, archiva todo en `publicados/` y devuelve el resumen.

    Si ya se subió y archivó (un reintento tras un reinicio), no vuelve a subir nada."""
    archivado = _archivado(ajustes, video)
    if archivado is not None:
        if video.exists():
            shutil.move(str(video), str(archivado / video.name))
        return _resultado(archivado, titulo)
    carpeta, destino = carpeta_trabajo(video), destino_de(ajustes, video)
    args = ["publicar", str(destino), "--plataforma", "youtube", "--titulo", titulo]
    args += ["--privacidad", "private", "--dir", str(carpeta)]
    if miniatura is not None:
        args += ["--miniatura", str(miniatura)]
    lanzar(ajustes.directos_skill_dir, *args)
    shutil.move(str(video), str(destino / video.name))  # el original sale de la carpeta vigilada
    for resto in ("miniatura.png", "miniatura.jpg"):
        (carpeta / resto).unlink(missing_ok=True)
    try:
        carpeta.rmdir()
    except OSError:
        pass  # queda algo más dentro: se deja para revisarlo a mano
    return _resultado(destino, titulo)


def resumen_cortes(ruta: Path) -> str:
    """Qué se cortó por secretos vistos en pantalla y qué tramos quedaron sin cortar, con su minuto."""
    if not ruta.exists():
        return ""
    datos = json.loads(ruta.read_text(encoding="utf-8"))
    cortados, omitidos = datos.get("cortados", []), datos.get("omitidos", [])

    def minuto(s: float) -> str:
        return f"{int(s // 60)}:{int(s % 60):02d}"

    partes = []
    if cortados:
        seg = sum(t["hasta"] - t["desde"] for t in cortados)
        partes.append(f"Se cortaron {len(cortados)} tramos con secretos en pantalla ({seg:.0f} s).")
    if omitidos:
        sitios = ", ".join(f"{minuto(t['desde'])}–{minuto(t['hasta'])}" for t in omitidos)
        partes.append(f"SIN cortar por ser muy largos (revísalos en el vídeo original): {sitios}.")
    partes.append(
        "El escaneo solo ve lo que sale 3 s o más y legible: revisa el vídeo antes de publicarlo."
    )
    return " ".join(partes)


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
