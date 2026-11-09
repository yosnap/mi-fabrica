"""Genera el reel de una corrida: texto hablado, voz, subtítulos y montaje."""

import json
import logging
from dataclasses import dataclass
from pathlib import Path

from fabrica.calidad import hechos as calidad_hechos
from fabrica.estaciones.reel import TextoReel, redactar_reel
from fabrica.estado import repositorio as repo
from fabrica.llm.clientes import crear_cliente
from fabrica.llm.consumo import atribuir
from fabrica.produccion.carrusel_png import sha256
from fabrica.produccion.reel_ass import generar_ass
from fabrica.produccion.reel_mp4 import COLA_S, duracion_de, montar, tramos_diapositivas
from fabrica.settings import cargar, modelo_para
from fabrica.voz.elevenlabs import Palabra, Voz, sintetizar
from fabrica.voz.pronunciacion import para_voz, restaurar

log = logging.getLogger("fabrica.reel")


@dataclass(frozen=True)
class ResultadoReel:
    ruta: Path
    duracion: float
    caracteres_voz: int
    avisos: list[str]
    titulo: str = ""


def _guardar_voz(carpeta: Path, texto: TextoReel, voz: Voz) -> None:
    """Guarda el guion y la voz con sus tiempos para rehacer el montaje sin volver a gastar voz."""
    (carpeta / "voz.mp3").write_bytes(voz.audio)
    datos = {
        **texto.model_dump(),
        "caracteres": voz.caracteres,
        "palabras": [[p.texto, p.inicio, p.fin] for p in voz.palabras],
    }
    (carpeta / "voz.json").write_text(json.dumps(datos, ensure_ascii=False), encoding="utf-8")


def _voz_guardada(carpeta: Path) -> tuple[TextoReel, Voz] | None:
    audio, datos = carpeta / "voz.mp3", carpeta / "voz.json"
    if not (audio.exists() and datos.exists()):
        return None
    d = json.loads(datos.read_text(encoding="utf-8"))
    palabras = [Palabra(*p) for p in d["palabras"]]
    # Las voces guardadas antes de elegir diapositivas y título cubrían todo el carrusel.
    texto = TextoReel(
        titulo=d.get("titulo", ""),
        diapositivas=d.get("diapositivas") or list(range(1, len(d["fragmentos"]) + 1)),
        fragmentos=d["fragmentos"],
    )
    return texto, Voz(audio.read_bytes(), palabras, d["caracteres"])


def producir_reel(run_id: str, nueva_voz: bool = False) -> ResultadoReel:
    """Rehace el reel de una corrida existente; repetirlo sustituye el anterior.

    Reutiliza el texto y la voz ya generados (no gasta créditos) salvo que se pida `nueva_voz`.
    """
    ajustes = cargar()
    # Las diapositivas sin interfaz de carrusel existen solo en corridas recientes.
    carrusel = repo.artefactos_de(run_id, "carrusel_reel") or repo.artefactos_de(run_id, "carrusel")
    if not carrusel:
        raise RuntimeError(f"La corrida {run_id} no tiene diapositivas de carrusel")
    todas = [ajustes.artefactos_dir / ruta for ruta, _ in carrusel]
    faltan = [r.name for r in todas if not r.exists()]
    if faltan:
        raise RuntimeError(f"Faltan los ficheros de diapositivas: {faltan}")
    descripciones = [meta.get("alt", "") for _, meta in carrusel]

    carpeta = ajustes.artefactos_dir / run_id / "reel"
    guardada = None if nueva_voz else _voz_guardada(carpeta)
    if guardada:
        texto, voz = guardada
        gastados = 0
    else:
        _, llm = crear_cliente(ajustes)
        with atribuir(run_id, "reel"):
            # Con nivel de texto el modelo se pasa de palabras de forma sistemática (101 y 120 frente a 85).
            texto = redactar_reel(
                llm,
                modelo_para("razonamiento", ajustes),
                repo.teleprompter_final(run_id),
                descripciones,
                hechos=calidad_hechos.elementos(),
            )
            hablada = sintetizar(para_voz(" ".join(f.strip() for f in texto.fragmentos)), ajustes)
            voz = Voz(hablada.audio, restaurar(hablada.palabras), hablada.caracteres)
        gastados = voz.caracteres
    fragmentos = texto.fragmentos
    locucion = " ".join(f.strip() for f in fragmentos)

    repo.borrar_artefactos(run_id, ["reel"])
    carpeta.mkdir(parents=True, exist_ok=True)
    if not guardada:
        _guardar_voz(carpeta, texto, voz)
    rutas = [todas[n - 1] for n in texto.diapositivas]
    audio = carpeta / "voz.mp3"
    total = duracion_de(audio) + COLA_S
    tramos = tramos_diapositivas(voz.palabras, [len(f.split()) for f in fragmentos], total)
    ass = carpeta / "reel.ass"
    ass.write_text(generar_ass(voz.palabras, total, texto.titulo), encoding="utf-8")
    (carpeta / "texto.txt").write_text(locucion + "\n", encoding="utf-8")
    mp4 = carpeta / "reel.mp4"
    verificacion = montar(rutas, tramos, audio, ass, mp4)

    repo.registrar_artefacto(
        run_id,
        "reel",
        str(mp4.relative_to(ajustes.artefactos_dir)),
        sha256(mp4),
        mp4.stat().st_size,
        {"duracion": round(verificacion.duracion, 2), "titulo": texto.titulo, "texto": locucion},
    )
    return ResultadoReel(mp4, verificacion.duracion, gastados, verificacion.avisos, texto.titulo)
