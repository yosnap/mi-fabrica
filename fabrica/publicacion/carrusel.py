"""Publica el carrusel en las cuentas de cada red a través del servicio del perfil (borrador o programado)."""

import logging
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from fabrica.produccion.carrusel_png import carrusel_a_pdf
from fabrica.publicacion.destinos import Destinos
from fabrica.publicacion.publicador import ERRORES_INCIERTOS, Publicador

log = logging.getLogger("fabrica.publicacion")

X_MAX_IMAGENES = 4  # X admite 4 imágenes por tuit


def proxima_publicacion(ahora: datetime, hora: str, zona: str) -> datetime:
    """Próxima ocurrencia de `hora` (HH:MM, hora local de `zona`) con 30 min de margen, en UTC."""
    local = ahora.astimezone(ZoneInfo(zona))
    h, m = (int(x) for x in hora.split(":"))
    candidata = local.replace(hour=h, minute=m, second=0, microsecond=0)
    if candidata <= local + timedelta(minutes=30):
        candidata += timedelta(days=1)
    return candidata.astimezone(UTC)


def ids_de_respuesta(r: object) -> list[int | str]:
    """Ids de post (números en SocialBu, cadenas en Linkpost) de la respuesta del servicio, sea una lista, un objeto o un objeto con `posts`."""
    if isinstance(r, list):
        return [i for x in r for i in ids_de_respuesta(x)]
    if isinstance(r, dict):
        if isinstance(r.get("id"), int | str) and r["id"] != "":
            return [r["id"]]
        for clave in ("posts", "items", "data"):
            if clave in r:
                return ids_de_respuesta(r[clave])
    return []


def _opciones(red: str, titulo: str, alts: list[str]) -> dict:
    if red == "linkedin":
        return {"document_title": titulo[:100]}
    return {"media_alt_text": alts[:X_MAX_IMAGENES] if red == "x" else alts}


def anotar_resultado(registrar: Callable[[dict], None] | None, resultado: dict) -> None:
    """Un fallo al anotar no debe abortar las demás redes: la red queda como 'en vuelo'."""
    if registrar is None:
        return
    try:
        registrar(resultado)
    except Exception:
        log.exception("No se pudo anotar el resultado de %s", resultado["red"])


def publicar_carrusel(
    sb: Publicador,
    textos: dict[str, str],
    rutas: list[Path],
    alts: list[str],
    titulo: str,
    publicar_en: datetime,
    borrador: bool,
    carpeta_tmp: Path,
    destinos: Destinos,
    registrar: Callable[[dict], None] | None = None,
    antes_de_enviar: Callable[[str], None] | None = None,
) -> list[dict]:
    """Un post por red. Un fallo en una red no impide las demás. Devuelve el resultado de cada una.

    `antes_de_enviar(red)` se llama justo antes de crear el post: si algo se corta después, la red
    queda marcada como en vuelo y no se reenvía a ciegas. Si el resultado de crear el post es
    dudoso (corte, timeout, respuesta ilegible) el resultado lleva `incierta: True`.
    """
    resultados: list[dict] = []
    for red, cuentas in destinos.items():
        if red not in textos:  # esa red ya salió (o está en vuelo) en un intento anterior
            continue
        creando = False
        try:
            ids_cuentas = list(sb.resolver_cuentas(cuentas).values())
            if red == "linkedin":  # el documento PDF es su formato nativo de carrusel
                pdf = carrusel_a_pdf(rutas, carpeta_tmp / "carrusel.pdf")
                adjuntos = [sb.subir(pdf)]
            else:
                imagenes = rutas[:X_MAX_IMAGENES] if red == "x" else rutas
                adjuntos = [sb.subir(r) for r in imagenes]
            if antes_de_enviar:
                antes_de_enviar(red)
            creando = True
            r = sb.crear_post(
                ids_cuentas,
                textos[red],
                publicar_en,
                adjuntos,
                _opciones(red, titulo, alts),
                borrador,
            )
            resultado = {"red": red, "ok": True, "ids": ids_de_respuesta(r), "respuesta": r}
        except Exception as e:  # noqa: BLE001 - una red no tumba a las demás
            incierta = creando and isinstance(e, ERRORES_INCIERTOS)
            log.warning("No se pudo publicar en %s: %s", red, e)
            resultado = {"red": red, "ok": False, "error": str(e)[:300], "incierta": incierta}
        resultados.append(resultado)
        anotar_resultado(registrar, resultado)
    return resultados
