"""Genera el reel de una corrida: guion por escenas, voz y montaje animado."""

import json
import logging
from dataclasses import dataclass
from pathlib import Path

from fabrica.calidad import hechos as calidad_hechos
from fabrica.estaciones.reel import TextoReel, redactar_reel
from fabrica.estado import repositorio as repo
from fabrica.llm.clientes import crear_cliente
from fabrica.llm.consumo import atribuir
from fabrica.orquestacion.eventos import carpeta_de_corrida, perfil_de_run_id
from fabrica.perfiles.claves import ajustes_de
from fabrica.produccion.carrusel_png import sha256
from fabrica.produccion.reel_animado import montar_animado, musica_para
from fabrica.produccion.reel_mp4 import COLA_S, duracion_de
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
    if not d.get("escenas"):
        # Los reeles anteriores eran diapositivas con voz: su guion no describe escenas.
        raise RuntimeError(
            "La voz guardada es de un reel de diapositivas y no sirve para el animado; "
            "repítelo con --nueva-voz (vuelve a escribir el guion y gasta voz)"
        )
    palabras = [Palabra(*p) for p in d["palabras"]]
    texto = TextoReel(titulo=d["titulo"], ganchos=d.get("ganchos", []), escenas=d["escenas"])
    return texto, Voz(audio.read_bytes(), palabras, d["caracteres"])


def producir_reel(
    run_id: str, nueva_voz: bool = False, consejo: str | None = None
) -> ResultadoReel:
    """Rehace el reel de una corrida existente; repetirlo sustituye el anterior.

    Reutiliza el texto y la voz ya generados (no gasta créditos) salvo que se pida `nueva_voz`.
    `consejo` es el de la idea de la corrida: si llega, el guion del reel se construye sobre él.
    """
    ajustes = cargar()
    # El carrusel solo da contexto al guion: el reel ya no enseña sus diapositivas.
    carrusel = repo.artefactos_de(run_id, "carrusel")
    if not carrusel:
        raise RuntimeError(f"La corrida {run_id} no tiene diapositivas de carrusel")
    descripciones = [meta.get("alt", "") for _, meta in carrusel]
    articulo = repo.articulo_elegido(run_id)
    hechos = calidad_hechos.elementos() + (
        calidad_hechos.del_articulo(articulo["texto"]) if articulo else []
    )

    carpeta = carpeta_de_corrida(ajustes.artefactos_dir, run_id) / "reel"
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
                hechos=hechos,
                consejo=consejo,
                articulo=articulo,
            )
            hablada = sintetizar(
                para_voz(" ".join(f.strip() for f in texto.fragmentos)),
                ajustes_de(perfil_de_run_id(run_id)),
            )
            voz = Voz(hablada.audio, restaurar(hablada.palabras), hablada.caracteres)
        gastados = voz.caracteres
    fragmentos = texto.fragmentos
    locucion = " ".join(f.strip() for f in fragmentos)

    repo.borrar_artefactos(run_id, ["reel"])
    carpeta.mkdir(parents=True, exist_ok=True)
    if not guardada:
        _guardar_voz(carpeta, texto, voz)
    audio = carpeta / "voz.mp3"
    total = duracion_de(audio) + COLA_S
    (carpeta / "texto.txt").write_text(locucion + "\n", encoding="utf-8")
    mp4 = carpeta / "reel.mp4"
    musica = musica_para(ajustes.musica_dir, run_id)
    verificacion = montar_animado(texto, voz.palabras, audio, mp4, total, musica, carpeta=carpeta)

    repo.registrar_artefacto(
        run_id,
        "reel",
        str(mp4.relative_to(ajustes.artefactos_dir)),
        sha256(mp4),
        mp4.stat().st_size,
        {"duracion": round(verificacion.duracion, 2), "titulo": texto.titulo, "texto": locucion},
    )
    return ResultadoReel(mp4, verificacion.duracion, gastados, verificacion.avisos, texto.titulo)
