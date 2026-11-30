"""Claves de cada perfil: viven en `<ficha>/env`, fuera del repositorio y con permisos 600.

Solo se admiten las claves de la lista cerrada `CLAVES`. CodeIA superpone su `env` (si existe) a los
ajustes globales; los demás perfiles nunca recaen en las claves globales de CodeIA."""

import fcntl
import logging
import os
import re
import stat
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from fabrica.perfiles import ficha
from fabrica.settings import Settings, cargar

# Clave del fichero -> campo de `Settings`.
CLAVES: dict[str, str] = {
    "TELEGRAM_BOT_TOKEN": "telegram_bot_token",
    "TELEGRAM_CHAT_ID": "telegram_chat_id",
    "SOCIALBU_API_KEY": "socialbu_api_key",
    "LINKPOST_API_KEY": "linkpost_api_key",
    "ELEVENLABS_API_KEY": "elevenlabs_api_key",
    "ELEVENLABS_VOICE_ID": "elevenlabs_voice_id",
    "BUNNY_STORAGE_CLAVE": "bunny_storage_clave",
    "BUNNY_STORAGE_ZONA": "bunny_storage_zona",
    "BUNNY_STORAGE_REGION": "bunny_storage_region",
    "BUNNY_STORAGE_CARPETA": "bunny_storage_carpeta",
    "BUNNY_URL_PUBLICA": "bunny_url_publica",
    "DRIVE_CUENTA_SERVICIO": "drive_cuenta_servicio",
    "DRIVE_CARPETA_ID": "drive_carpeta_id",
}
NOMBRE_FICHERO = "env"
_IDENTIFICADOR = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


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
    """Valor sin comillas; sin ellas, un ` #` abre un comentario hasta el final de la línea."""
    valor = bruto.strip()
    if len(valor) >= 2 and valor[0] in "\"'" and valor[0] in valor[1:]:
        return valor[1 : valor.index(valor[0], 1)]
    return re.split(r"(?:^|\s)#", valor, maxsplit=1)[0].strip()


def _analizar(linea: str) -> tuple[str, str] | None:
    """(nombre, valor) de una línea `CLAVE=valor` (admite `export `); None si no tiene esa forma."""
    nombre, separador, valor = linea.removeprefix("export ").partition("=")
    nombre = nombre.strip()
    if not separador or not _IDENTIFICADOR.fullmatch(nombre):
        return None
    return nombre, valor


def leer(perfil: str) -> dict[str, str]:
    """Claves del `env` del perfil. Sin fichero devuelve {}; con permisos o claves malas, lanza.

    Un valor vacío se ignora: no pisa el ajuste global."""
    ruta = ruta_env(perfil)
    if not ruta.is_file():
        return {}
    _comprobar_permisos(ruta)
    claves: dict[str, str] = {}
    for n, linea in enumerate(ruta.read_text(encoding="utf-8").splitlines(), start=1):
        linea = linea.strip()
        if not linea or linea.startswith("#"):
            continue
        analizada = _analizar(linea)
        if analizada is None:
            # Nunca se cita la línea: podría ser un token pegado sin su nombre.
            raise ClavesInvalidas(f"Línea {n} de {ruta}: no tiene la forma CLAVE=valor")
        nombre, valor = analizada
        if nombre not in CLAVES:
            raise ClavesInvalidas(
                f"Línea {n} de {ruta}: clave no admitida {nombre!r}. Admitidas: {', '.join(CLAVES)}"
            )
        if limpio := _valor(valor):
            claves[nombre] = limpio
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

    Un perfil con el `env` mal (permisos, claves) o con un token ya usado por otro perfil se salta
    con un aviso: no frena a los demás. Los tokens nunca se escriben en el aviso."""
    log = logging.getLogger("fabrica.claves")
    listos: list[str] = []
    dueno_del_token: dict[str, str] = {}
    for perfil in ficha.perfiles_con_ficha():
        try:
            a = ajustes_de(perfil)
        except ClavesInvalidas as e:
            log.error("El bot de %s no arranca: %s", perfil, e)
            continue
        if not (a.telegram_bot_token and a.telegram_chat_id is not None):
            continue
        otro = dueno_del_token.get(a.telegram_bot_token)
        if otro is not None:
            log.error(
                "El bot de %s no arranca: usa el mismo token de Telegram que %s. "
                "Cada perfil necesita su propio bot (TELEGRAM_BOT_TOKEN en su env).",
                perfil,
                otro,
            )
            continue
        dueno_del_token[a.telegram_bot_token] = perfil
        listos.append(perfil)
    return listos


@contextmanager
def _bloqueado(ruta: Path) -> Iterator[None]:
    """Exclusión entre procesos para modificar el `env`: bloqueo sobre un fichero aparte."""
    descriptor = os.open(ruta.with_name(f".{NOMBRE_FICHERO}.lock"), os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(descriptor, fcntl.LOCK_EX)
        yield
    finally:
        os.close(descriptor)


def _citar(nombre: str, valor: str) -> str:
    """El valor tal como se escribe en el `env`: entre comillas si de otro modo `leer` lo recortaría."""
    if valor == valor.strip() and "#" not in valor and valor[:1] not in "\"'":
        return valor
    for comilla in ('"', "'"):
        if comilla not in valor:
            return f"{comilla}{valor}{comilla}"
    raise ClavesInvalidas(f"El valor de {nombre} mezcla comillas simples y dobles")


def guardar_claves(perfil: str, cambios: dict[str, str | None]) -> Path:
    """Escribe o quita claves del `env` del perfil (lo crea si falta) conservando el modo 600.

    Un valor `None` quita la clave. Solo se admiten las claves de `CLAVES`; el resto de líneas se respeta."""
    desconocidas = [n for n in cambios if n not in CLAVES]
    if desconocidas:
        raise ClavesInvalidas(f"Clave no admitida: {', '.join(desconocidas)}")
    for nombre, valor in cambios.items():
        if valor is not None and ("\n" in valor or "\r" in valor):
            raise ClavesInvalidas(f"El valor de {nombre} no puede tener saltos de línea")
    ruta = ruta_env(perfil)
    if not ruta.parent.is_dir():
        raise ficha.FichaInvalida(f"No existe la ficha del perfil: {ruta.parent}")
    with _bloqueado(ruta):
        lineas: list[str] = []
        if ruta.is_file():
            _comprobar_permisos(ruta)
            lineas = [
                l
                for l in ruta.read_text(encoding="utf-8").splitlines()
                if (_analizar(l.strip()) or ("", ""))[0] not in cambios
            ]
        lineas += [f"{n}={_citar(n, v)}" for n, v in cambios.items() if v is not None]
        # Temporal único en la misma carpeta; mkstemp lo crea ya con 600.
        descriptor, nombre_temporal = tempfile.mkstemp(
            dir=ruta.parent, prefix=f".{NOMBRE_FICHERO}."
        )
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as f:
                f.write("\n".join(lineas) + "\n")
            os.replace(nombre_temporal, ruta)
        except BaseException:
            Path(nombre_temporal).unlink(missing_ok=True)
            raise
    return ruta


def guardar_chat(perfil: str, chat_id: int) -> Path:
    """Escribe TELEGRAM_CHAT_ID en el `env` del perfil (lo crea si falta) conservando el modo 600."""
    return guardar_claves(perfil, {"TELEGRAM_CHAT_ID": str(chat_id)})
