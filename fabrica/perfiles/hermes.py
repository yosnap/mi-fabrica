"""Lector de solo lectura de un perfil de Hermes, con lista cerrada de ficheros.

El perfil principal vive en la raíz de ~/.hermes; el resto, en ~/.hermes/profiles/<nombre>.
Nunca se abre nada que no esté en PERMITIDOS (ni `.env`, ni `auth.json`, ni `secrets/`)."""

import os
from pathlib import Path

from fabrica.perfiles.ficha import FichaInvalida, validar_nombre

PRINCIPAL = "principal"
PERMITIDOS = ("SOUL.md", "memories/USER.md", "memories/MEMORY.md")


def raiz() -> Path:
    return Path(os.environ.get("FABRICA_HERMES_DIR", Path.home() / ".hermes")).resolve()


def carpeta(perfil_hermes: str) -> Path:
    base = raiz()
    if validar_nombre(perfil_hermes) == PRINCIPAL:
        return base
    ruta = (base / "profiles" / perfil_hermes).resolve()
    if ruta.parent != base / "profiles":
        raise FichaInvalida(f"El perfil de Hermes {perfil_hermes!r} queda fuera de {base}")
    return ruta


def leer(perfil_hermes: str, relativo: str) -> str | None:
    """Texto de un fichero permitido, o None si no existe."""
    if relativo not in PERMITIDOS:
        raise PermissionError(f"Fichero de Hermes no permitido: {relativo!r}")
    dir_perfil = carpeta(perfil_hermes)
    ruta = (dir_perfil / relativo).resolve()
    if not ruta.is_relative_to(dir_perfil):
        raise PermissionError(f"{relativo!r} apunta fuera del perfil de Hermes")
    return ruta.read_text(encoding="utf-8") if ruta.is_file() else None


def voz(perfil_hermes: str) -> str | None:
    return leer(perfil_hermes, "SOUL.md")


def memorias(perfil_hermes: str) -> str:
    partes = [leer(perfil_hermes, r) for r in PERMITIDOS[1:]]
    return "\n§\n".join(p for p in partes if p)
