"""Produce un short explicativo: pantallas, voz con tiempos por palabra, subtítulos y montaje."""

import json
import logging
from dataclasses import dataclass
from pathlib import Path

from fabrica.estado import repositorio as repo
from fabrica.orquestacion.eventos import carpeta_de_corrida, perfil_de_run_id
from fabrica.perfiles.claves import ajustes_de
from fabrica.produccion.carrusel_png import sha256
from fabrica.produccion.reel_ass import generar_ass
from fabrica.produccion.reel_mp4 import COLA_S, duracion_de, montar, tramos_diapositivas
from fabrica.settings import Settings
from fabrica.shorts.guion import Short, texto_hablado
from fabrica.shorts.pantallas import renderizar
from fabrica.voz.elevenlabs import Palabra, Voz, sintetizar
from fabrica.voz.pronunciacion import para_voz, restaurar

log = logging.getLogger("fabrica.shorts")

TIPO_ARTEFACTO = "short"


@dataclass(frozen=True)
class ResultadoShort:
    ruta: Path
    duracion: float
    caracteres_voz: int
    avisos: list[str]
    titulo: str


def _voz_guardada(carpeta: Path) -> Voz | None:
    audio, datos = carpeta / "voz.mp3", carpeta / "voz.json"
    if not (audio.exists() and datos.exists()):
        return None
    d = json.loads(datos.read_text(encoding="utf-8"))
    return Voz(audio.read_bytes(), [Palabra(*p) for p in d["palabras"]], d["caracteres"])


def _escribir(ruta: Path, datos: bytes) -> None:
    """Escritura atómica: un corte a medias no deja un fichero roto que haga fallar todos los reintentos."""
    temporal = ruta.with_name(ruta.name + ".tmp")
    temporal.write_bytes(datos)
    temporal.replace(ruta)


def _guardar_voz(carpeta: Path, voz: Voz) -> None:
    # El json va el último: la voz solo cuenta como guardada cuando están los dos ficheros.
    _escribir(carpeta / "voz.mp3", voz.audio)
    datos = {
        "caracteres": voz.caracteres,
        "palabras": [[p.texto, p.inicio, p.fin] for p in voz.palabras],
    }
    _escribir(carpeta / "voz.json", json.dumps(datos, ensure_ascii=False).encode("utf-8"))


def producir_short(run_id: str, short: Short, ajustes: Settings) -> ResultadoShort:
    """Rehace el short de `run_id`. Reutiliza la voz ya generada si existe: no vuelve a gastar créditos."""
    carpeta = carpeta_de_corrida(ajustes.artefactos_dir, run_id) / "short"
    carpeta.mkdir(parents=True, exist_ok=True)
    voz = _voz_guardada(carpeta)
    gastados = 0
    if voz is None:
        hablada = sintetizar(para_voz(texto_hablado(short)), ajustes_de(perfil_de_run_id(run_id)))
        voz = Voz(hablada.audio, restaurar(hablada.palabras), hablada.caracteres)
        _guardar_voz(carpeta, voz)
        gastados = voz.caracteres
    pantallas = renderizar(short, carpeta / "pantallas")
    total = duracion_de(carpeta / "voz.mp3") + COLA_S
    tramos = tramos_diapositivas(voz.palabras, [len(f.split()) for f in short.fragmentos], total)
    ass = carpeta / "short.ass"
    # Sin tarjeta de título: la primera pantalla ya lo lleva arriba.
    ass.write_text(generar_ass(voz.palabras, total, "", claro=True), encoding="utf-8")
    mp4 = carpeta / "short.mp4"
    verificacion = montar(pantallas, tramos, carpeta / "voz.mp3", ass, mp4, pantalla_completa=True)
    repo.borrar_artefactos(run_id, [TIPO_ARTEFACTO])
    repo.registrar_artefacto(
        run_id,
        TIPO_ARTEFACTO,
        str(mp4.relative_to(ajustes.artefactos_dir)),
        sha256(mp4),
        mp4.stat().st_size,
        {
            "duracion": round(verificacion.duracion, 2),
            "titulo": short.titulo,
            "texto": texto_hablado(short),
        },
    )
    return ResultadoShort(mp4, verificacion.duracion, gastados, verificacion.avisos, short.titulo)
