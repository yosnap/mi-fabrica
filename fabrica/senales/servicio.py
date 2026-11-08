"""Recoge, clasifica y guarda las señales del mercado. Lo usa el CLI."""

import logging

from fabrica.busqueda.brave import BuscadorBrave
from fabrica.llm.clientes import crear_cliente
from fabrica.senales import repositorio as repo
from fabrica.senales.clasificar import clasificar
from fabrica.senales.modelos import Bruta
from fabrica.senales.recoger import consultas_de_necesidad, desde_web
from fabrica.settings import Settings, modelo_para
from fabrica.vigilancia.modelos import ErrorFuente
from fabrica.vigilancia.youtube import YouTube

log = logging.getLogger("fabrica.senales")


def _comentarios(a: Settings) -> list[Bruta]:
    youtube = YouTube(a.youtube_api_key)
    brutas: list[Bruta] = []
    for video, titulo in repo.videos_con_comentarios():
        brutas += youtube.comentarios(video, titulo)
    return brutas


def _nuevas(brutas: list[Bruta]) -> list[Bruta]:
    """Las que aún no están guardadas; así no se paga dos veces por clasificar lo mismo."""
    por_fuente: dict[str, list[Bruta]] = {}
    for b in brutas:
        por_fuente.setdefault(b.fuente, []).append(b)
    nuevas: list[Bruta] = []
    for fuente, lista in por_fuente.items():
        ya = repo.conocidas(fuente, [b.id_externo for b in lista])
        nuevas += [b for b in lista if b.id_externo not in ya]
    return nuevas


def recoger_senales(a: Settings) -> str:
    """Recoge de las fuentes disponibles, clasifica lo nuevo y lo guarda. Devuelve un resumen."""
    _, llm = crear_cliente(a)
    brutas: list[Bruta] = []
    avisos: list[str] = []
    if a.youtube_api_key:
        try:
            brutas += _comentarios(a)
        except ErrorFuente as e:
            avisos.append(f"comentarios de YouTube: {e}")
    else:
        avisos.append("YouTube omitido: falta YOUTUBE_API_KEY")
    if a.brave_api_key:
        try:
            consultas = consultas_de_necesidad(llm, modelo_para("texto", a))
            brutas += desde_web(BuscadorBrave(a.brave_api_key), consultas)
        except Exception as e:  # noqa: BLE001 - la web es una fuente más, no tumba la recogida
            avisos.append(f"búsqueda web: {type(e).__name__}")
    else:
        avisos.append("Web omitida: falta BRAVE_API_KEY")
    nuevas = _nuevas(brutas)
    senales = clasificar(llm, modelo_para("texto", a), nuevas)
    guardadas = repo.guardar(senales)
    partes = [
        f"{len(brutas)} textos recogidos, {len(nuevas)} nuevos, {guardadas} señales guardadas"
    ]
    return "; ".join(partes + avisos)
