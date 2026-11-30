"""Interfaz común de los servicios de publicación: SocialBu y Linkpost la implementan."""

from datetime import datetime
from pathlib import Path
from typing import Protocol

from fabrica.publicacion.destinos import (
    SinDestinos,
    clave_linkpost_de,
    clave_socialbu_de,
    servicio_de,
)
from fabrica.publicacion.linkpost import ErrorIncierto as ErrorInciertoLinkpost
from fabrica.publicacion.linkpost import LinkPost
from fabrica.publicacion.socialbu import ErrorIncierto as ErrorInciertoSocialBu
from fabrica.publicacion.socialbu import SocialBu
from fabrica.settings import cargar

# Errores tras los que no se sabe si el post llegó a crearse, sea cual sea el servicio.
ERRORES_INCIERTOS = (ErrorInciertoSocialBu, ErrorInciertoLinkpost)


class Publicador(Protocol):
    """Lo que necesita publicar un carrusel, un reel o un short: siempre como borrador."""

    def resolver_cuentas(self, deseadas: list[tuple[str, str]]) -> dict[tuple[str, str], int]: ...

    def subir(self, ruta: Path) -> str: ...

    def crear_post(
        self,
        cuentas: list[int],
        contenido: str,
        publicar_en: datetime,
        adjuntos: list[str] | None = None,
        opciones: dict | None = None,
        borrador: bool = True,
        formato: str = "reel",
    ) -> dict: ...


def publicador_de(perfil: str) -> Publicador:
    """Publicador del servicio que declara el perfil, con la clave del propio perfil."""
    servicio = servicio_de(perfil)
    if servicio == "socialbu":
        return SocialBu(clave_socialbu_de(perfil))
    if servicio == "linkpost":
        return LinkPost(clave_linkpost_de(perfil), zona=cargar().zona_horaria)
    raise SinDestinos(f"Servicio de publicación sin implementar: {servicio}")
