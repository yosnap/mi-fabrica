"""Servicio de publicación de un perfil desde Ajustes del panel: elegir SocialBu o Linkpost y probar Linkpost.

El servicio se escribe en `destinos.toml` (clave `servicio`, con copia `.bak` previa) y la clave de Linkpost en
el `env` del perfil (permisos 600). Los secretos no salen de aquí hacia el navegador y ningún mensaje los lleva."""

import logging
import re
import shutil
import threading
import tomllib

import httpx

from fabrica.guia.configuracion import _escribir_privado, restaurando
from fabrica.perfiles import claves, ficha
from fabrica.publicacion import destinos
from fabrica.publicacion.linkpost import ErrorLinkpost, LinkPost
from fabrica.settings import cargar

log = logging.getLogger("fabrica.publicacion")
_CERROJO = threading.Lock()
_LINEA_SERVICIO = re.compile(r"^\s*servicio\s*=")
NOMBRES = {"socialbu": "SocialBu", "linkpost": "Linkpost"}


class ConfiguracionInvalida(Exception):
    """Lo enviado no es válido. `errores` son mensajes claros que nunca incluyen valores."""

    def __init__(self, errores: list[str]):
        super().__init__("; ".join(errores))
        self.errores = errores


def estado(perfil: str) -> dict:
    """Lo que enseña el panel: servicio elegido y, de las claves, solo si están definidas."""
    vacio = {"servicio": destinos.SERVICIO_POR_DEFECTO, "linkpost_definida": False, "aviso": ""}
    try:
        a = claves.ajustes_de(perfil)
        ruta = ficha.fichero(destinos.NOMBRE_FICHERO, perfil)
        datos = tomllib.loads(ruta.read_text(encoding="utf-8")) if ruta.is_file() else {}
    except (ficha.FichaInvalida, claves.ClavesInvalidas, OSError, ValueError):
        return {**vacio, "aviso": "No se ha podido leer la configuración de este perfil."}
    servicio = datos.get("servicio", destinos.SERVICIO_POR_DEFECTO)
    return {
        "servicio": servicio if servicio in destinos.SERVICIOS else destinos.SERVICIO_POR_DEFECTO,
        "linkpost_definida": bool(a.linkpost_api_key),
        "aviso": "",
    }


def _fijar_servicio(perfil: str, servicio: str) -> None:
    """Pone `servicio` en destinos.toml respetando el resto; copia `.bak` antes de modificar uno existente."""
    ruta = ficha.fichero(destinos.NOMBRE_FICHERO, perfil)
    existe = ruta.is_file()
    lineas = ruta.read_text(encoding="utf-8").splitlines() if existe else []
    nueva = f'servicio = "{servicio}"'
    posicion = next((i for i, l in enumerate(lineas) if _LINEA_SERVICIO.match(l)), None)
    resto = [l for i, l in enumerate(lineas) if not _LINEA_SERVICIO.match(l) or i == posicion]
    if posicion is not None:
        resto[resto.index(lineas[posicion])] = nueva
    else:
        tabla = next((i for i, l in enumerate(resto) if l.lstrip().startswith("[")), len(resto))
        resto.insert(tabla, nueva)
    texto = "\n".join(resto) + "\n"
    if tomllib.loads(texto).get("servicio") != servicio:
        raise ficha.FichaInvalida("No se pudo escribir servicio en destinos.toml")
    if existe:
        modo = ruta.stat().st_mode & 0o777
        shutil.copy2(ruta, ruta.with_name(ruta.name + ".bak"))
        _escribir_privado(ruta, texto)
        ruta.chmod(modo)
    else:
        _escribir_privado(ruta, texto)


def guardar(perfil: str, datos: dict) -> None:
    """Valida y guarda servicio y clave de Linkpost; `ConfiguracionInvalida` si algo falla.

    Una clave vacía no sobrescribe la que ya hay."""
    servicio = (datos.get("servicio") or "").strip().lower()
    clave = (datos.get("linkpost_clave") or "").strip()
    errores: list[str] = []
    if servicio not in destinos.SERVICIOS:
        raise ConfiguracionInvalida(["El servicio de publicación elegido no es válido."])
    if clave and not clave.startswith("lp_"):
        errores.append("La clave de Linkpost debe empezar por lp_ (Developers > API en Linkpost).")
    if servicio == "linkpost" and not clave:
        try:
            definida = bool(claves.ajustes_de(perfil).linkpost_api_key)
        except (claves.ClavesInvalidas, OSError):
            raise ConfiguracionInvalida(
                ["No se puede leer el env del perfil (comprueba que tiene permisos 600)."]
            ) from None
        if not definida:
            errores.append("Falta la clave de Linkpost.")
    if errores:
        raise ConfiguracionInvalida(errores)
    ruta = ficha.fichero(destinos.NOMBRE_FICHERO, perfil)
    with (
        _CERROJO,
        restaurando(claves.ruta_env(perfil), ruta, ruta.with_name(ruta.name + ".bak")),
    ):
        if clave:
            claves.guardar_claves(perfil, {"LINKPOST_API_KEY": clave})
        _fijar_servicio(perfil, servicio)
    log.warning(
        "Servicio de publicación de %s cambiado desde el panel: %s (clave de Linkpost %s)",
        perfil,
        servicio,
        "actualizada" if clave else "sin cambios",
    )


def probar(perfil: str, transporte: httpx.BaseTransport | None = None) -> tuple[bool, str]:
    """Pide a Linkpost la lista de cuentas con la clave guardada. Devuelve (éxito, mensaje sin secretos)."""
    try:
        clave = claves.ajustes_de(perfil).linkpost_api_key
    except (claves.ClavesInvalidas, OSError):
        return False, "No se puede leer la configuración del perfil."
    if not clave:
        return False, "Este perfil no tiene clave de Linkpost guardada."
    try:
        cuentas = LinkPost(clave, transporte, cargar().zona_horaria).cuentas()
    except ErrorLinkpost as e:
        log.warning("Prueba de conexión con Linkpost de %s fallida: %s", perfil, e)
        return False, f"Linkpost ha respondido con un error: {e}"
    if not cuentas:
        return True, "Conexión correcta, pero la clave no tiene ninguna cuenta conectada."
    detalle = "; ".join(f"{c.get('platform', '?')}: {c.get('name', '?')}" for c in cuentas)
    return True, f"Conexión correcta: {len(cuentas)} cuenta(s) conectada(s). {detalle}."
