"""Claves de cada perfil: viven en `<ficha>/env`, fuera del repositorio y con permisos 600.

Solo se admiten las claves de la lista cerrada `CLAVES`. CodeIA superpone su `env` (si existe) a los
ajustes globales; los demás perfiles nunca recaen en las claves globales de CodeIA."""

import os
import stat
from pathlib import Path

from fabrica.perfiles import ficha
from fabrica.settings import Settings, cargar

# Clave del fichero -> campo de `Settings`.
CLAVES: dict[str, str] = {
    "TELEGRAM_BOT_TOKEN": "telegram_bot_token",
    "TELEGRAM_CHAT_ID": "telegram_chat_id",
    "SOCIALBU_API_KEY": "socialbu_api_key",
    "ELEVENLABS_API_KEY": "elevenlabs_api_key",
    "ELEVENLABS_VOICE_ID": "elevenlabs_voice_id",
}
NOMBRE_FICHERO = "env"


class ClavesInvalidas(Exception):
    """El `env` del perfil tiene permisos distintos de 600, una clave no admitida o un valor ilegible."""


def ruta_env(perfil: str) -> Path:
    return ficha.carpeta(perfil) / NOMBRE_FICHERO


def _comprobar_permisos(ruta: Path) -> None:
    modo = stat.S_IMODE(ruta.stat().st_mode)
    if modo != 0o600:
        raise ClavesInvalidas(
            f"El fichero {ruta} tiene permisos {modo:o}; debe ser 600 (chmod 600 {ruta})"
        )


def _valor(bruto: str) -> str:
    valor = bruto.strip()
    if len(valor) >= 2 and valor[0] == valor[-1] and valor[0] in "\"'":
        valor = valor[1:-1]
    return valor


def leer(perfil: str) -> dict[str, str]:
    """Claves del `env` del perfil. Sin fichero devuelve {}; con permisos o claves malas, lanza."""
    ruta = ruta_env(perfil)
    if not ruta.is_file():
        return {}
    _comprobar_permisos(ruta)
    claves: dict[str, str] = {}
    for n, linea in enumerate(ruta.read_text(encoding="utf-8").splitlines(), start=1):
        linea = linea.strip()
        if not linea or linea.startswith("#"):
            continue
        nombre, separador, valor = linea.partition("=")
        nombre = nombre.strip()
        if not separador or nombre not in CLAVES:
            # Nunca se cita el valor: puede ser un secreto.
            raise ClavesInvalidas(
                f"Línea {n} de {ruta}: clave no admitida {nombre!r}. Admitidas: {', '.join(CLAVES)}"
            )
        claves[nombre] = _valor(valor)
    return claves


def ajustes_de(perfil: str) -> Settings:
    """Ajustes con las claves del perfil. Los perfiles distintos de CodeIA parten sin ninguna clave de canal."""
    datos = leer(perfil)
    base = cargar()
    if perfil != ficha.PERFIL_POR_DEFECTO:
        base = base.model_copy(
            update={campo: None if campo == "telegram_chat_id" else "" for campo in CLAVES.values()}
        )
    cambios: dict[str, object] = {}
    for nombre, valor in datos.items():
        campo = CLAVES[nombre]
        if campo == "telegram_chat_id":
            try:
                cambios[campo] = int(valor) if valor else None
            except ValueError:
                raise ClavesInvalidas(
                    f"TELEGRAM_CHAT_ID de {ruta_env(perfil)} no es un número"
                ) from None
        else:
            cambios[campo] = valor
    return base.model_copy(update=cambios)


def perfiles_con_bot() -> list[str]:
    """Perfiles con ficha y con token de bot propio (o, CodeIA, el global) y chat vinculado.

    Un perfil con el `env` mal (permisos, claves) se salta con un aviso: no frena a los demás."""
    import logging

    log = logging.getLogger("fabrica.claves")
    listos = []
    for perfil in ficha.perfiles_con_ficha():
        try:
            a = ajustes_de(perfil)
        except ClavesInvalidas as e:
            log.error("El bot de %s no arranca: %s", perfil, e)
            continue
        if a.telegram_bot_token and a.telegram_chat_id is not None:
            listos.append(perfil)
    return listos


def guardar_chat(perfil: str, chat_id: int) -> Path:
    """Escribe TELEGRAM_CHAT_ID en el `env` del perfil (lo crea si falta) conservando el modo 600."""
    ruta = ruta_env(perfil)
    if not ruta.parent.is_dir():
        raise ficha.FichaInvalida(f"No existe la ficha del perfil: {ruta.parent}")
    lineas: list[str] = []
    if ruta.is_file():
        _comprobar_permisos(ruta)
        lineas = [
            l
            for l in ruta.read_text(encoding="utf-8").splitlines()
            if l.partition("=")[0].strip() != "TELEGRAM_CHAT_ID"
        ]
    lineas.append(f"TELEGRAM_CHAT_ID={chat_id}")
    temporal = ruta.with_name(f".{NOMBRE_FICHERO}.tmp")
    # El fichero nace ya con 600: el token nunca está legible por otros, ni un instante.
    descriptor = os.open(temporal, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as f:
        f.write("\n".join(lineas) + "\n")
    temporal.chmod(0o600)
    os.replace(temporal, ruta)
    return ruta
