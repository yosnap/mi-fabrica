"""Contexto del perfil activo que reciben las estaciones de razonamiento.

`NICHO` y `PERFIL` salen de la ficha del perfil (~/.config/mi-fabrica/perfiles/<perfil>/perfil.toml);
para cambiar el enfoque se edita la ficha, no el código."""

from functools import cache

from fabrica.perfiles import ficha


@cache
def _ficha() -> ficha.Ficha:
    return ficha.cargar()


def __getattr__(nombre: str) -> str:
    if nombre == "NICHO":
        return _ficha().nicho
    if nombre == "PERFIL":
        return _ficha().perfil
    if nombre == "PUBLICO":
        return _ficha().publico
    raise AttributeError(nombre)
