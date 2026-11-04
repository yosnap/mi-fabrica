"""Genera el reel de una corrida: texto hablado, voz, subtítulos y montaje."""

import logging
import shutil
from dataclasses import dataclass
from pathlib import Path

from fabrica.estaciones.reel import redactar_reel, texto_hablado
from fabrica.estado import repositorio as repo
from fabrica.llm.clientes import crear_cliente
from fabrica.llm.consumo import atribuir
from fabrica.produccion.carrusel_png import sha256
from fabrica.produccion.reel_ass import generar_ass
from fabrica.produccion.reel_mp4 import COLA_S, duracion_de, montar, tramos_diapositivas
from fabrica.settings import cargar, modelo_para
from fabrica.voz.elevenlabs import sintetizar

log = logging.getLogger("fabrica.reel")


@dataclass(frozen=True)
class ResultadoReel:
    ruta: Path
    duracion: float
    caracteres_voz: int
    avisos: list[str]


def producir_reel(run_id: str) -> ResultadoReel:
    """Rehace el reel de una corrida existente; repetirlo sustituye el anterior."""
    ajustes = cargar()
    carrusel = repo.artefactos_de(run_id, "carrusel")
    if not carrusel:
        raise RuntimeError(f"La corrida {run_id} no tiene diapositivas de carrusel")
    rutas = [ajustes.artefactos_dir / ruta for ruta, _ in carrusel]
    faltan = [r.name for r in rutas if not r.exists()]
    if faltan:
        raise RuntimeError(f"Faltan los ficheros de diapositivas: {faltan}")
    descripciones = [meta.get("alt", "") for _, meta in carrusel]

    _, llm = crear_cliente(ajustes)
    with atribuir(run_id, "reel"):
        texto = redactar_reel(
            llm, modelo_para("texto", ajustes), repo.teleprompter_final(run_id), descripciones
        )
        locucion = texto_hablado(texto)
        voz = sintetizar(locucion, ajustes)

    carpeta = ajustes.artefactos_dir / run_id / "reel"
    repo.borrar_artefactos(run_id, ["reel"])
    shutil.rmtree(carpeta, ignore_errors=True)
    carpeta.mkdir(parents=True)
    audio = carpeta / "voz.mp3"
    audio.write_bytes(voz.audio)
    total = duracion_de(audio) + COLA_S
    tramos = tramos_diapositivas(voz.palabras, [len(f.split()) for f in texto.fragmentos], total)
    ass = carpeta / "reel.ass"
    ass.write_text(generar_ass(voz.palabras, total), encoding="utf-8")
    (carpeta / "texto.txt").write_text(locucion + "\n", encoding="utf-8")
    mp4 = carpeta / "reel.mp4"
    verificacion = montar(rutas, tramos, audio, ass, mp4)

    repo.registrar_artefacto(
        run_id,
        "reel",
        str(mp4.relative_to(ajustes.artefactos_dir)),
        sha256(mp4),
        mp4.stat().st_size,
        {"duracion": round(verificacion.duracion, 2), "texto": locucion},
    )
    return ResultadoReel(mp4, verificacion.duracion, voz.caracteres, verificacion.avisos)
