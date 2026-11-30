"""Publica el reel en las cuentas de vídeo del servicio del perfil (borrador o programado)."""

import logging
from collections.abc import Callable, Iterable
from datetime import datetime
from pathlib import Path

from fabrica.publicacion.carrusel import anotar_resultado, ids_de_respuesta
from fabrica.publicacion.destinos import Destinos
from fabrica.publicacion.etiquetado import linea_voz_ia
from fabrica.publicacion.publicador import ERRORES_INCIERTOS, Publicador

log = logging.getLogger("fabrica.publicacion")


def textos_reel(titulo: str, redes: Iterable[str], enlace: str | None = None) -> dict[str, str]:
    """El mismo texto corto para cada red: el título del reel, el enlace al artículo de partida
    (si hay) y la nota de voz generada con IA."""
    texto = f"{titulo}\n\n" + (f"{enlace}\n\n" if enlace else "") + linea_voz_ia()
    return {red: texto for red in redes}


def publicar_reel(
    sb: Publicador,
    textos: dict[str, str],
    video: Path,
    publicar_en: datetime,
    borrador: bool,
    destinos: Destinos,
    registrar: Callable[[dict], None] | None = None,
    antes_de_enviar: Callable[[str], None] | None = None,
    formato: str = "reel",
) -> list[dict]:
    """Un post de vídeo por red; el vídeo se sube una sola vez. Un fallo en una red no impide las demás."""
    resultados: list[dict] = []
    token: str | None = None
    extra = {} if formato == "reel" else {"formato": formato}  # el reel es el valor por defecto
    for red, cuentas in destinos.items():
        if red not in textos:
            continue
        creando = False
        try:
            ids_cuentas = list(sb.resolver_cuentas(cuentas).values())
            if token is None:
                token = sb.subir(video)
            if antes_de_enviar:
                antes_de_enviar(red)
            creando = True
            r = sb.crear_post(
                ids_cuentas, textos[red], publicar_en, [token], None, borrador, **extra
            )
            resultado = {"red": red, "ok": True, "ids": ids_de_respuesta(r), "respuesta": r}
        except Exception as e:  # noqa: BLE001 - una red no tumba a las demás
            incierta = creando and isinstance(e, ERRORES_INCIERTOS)
            log.warning("No se pudo publicar el reel en %s: %s", red, e)
            resultado = {"red": red, "ok": False, "error": str(e)[:300], "incierta": incierta}
        resultados.append(resultado)
        anotar_resultado(registrar, resultado)
    return resultados
