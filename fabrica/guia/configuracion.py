"""Configuración del almacén de guías de un perfil desde Ajustes del panel.

Escribe donde el código de alojamiento ya lee: `almacen_guias` en el `perfil.toml` y las claves en el `env`
del perfil (permisos 600). El JSON de la cuenta de servicio de Drive se guarda en la carpeta de la ficha, también
con 600. Los secretos no salen de aquí hacia el navegador y ningún mensaje lleva valores."""

import json
import logging
import os
import re
import secrets
import tempfile
import threading
import tomllib
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import httpx

from fabrica.guia import almacen as almacenes
from fabrica.guia.bunny import _SEGMENTO, _carpeta, host_de
from fabrica.guia.drive import cargar_cuenta
from fabrica.perfiles import claves, ficha

log = logging.getLogger("fabrica.guia")
_CERROJO = threading.Lock()

FICHERO_CUENTA = "drive-cuenta-servicio.json"
PDF_DE_PRUEBA = b"%PDF-1.4\n1 0 obj<</Type/Catalog>>endobj\ntrailer<</Root 1 0 R>>\n%%EOF\n"
_ID_CARPETA = re.compile(r"^[A-Za-z0-9_-]{5,128}$")
_LINEA_ALMACEN = re.compile(r"^\s*almacen_guias\s*=")


class ConfiguracionInvalida(Exception):
    """Lo enviado no es válido. `errores` son mensajes claros que nunca incluyen valores."""

    def __init__(self, errores: list[str]):
        super().__init__("; ".join(errores))
        self.errores = errores


def estado(perfil: str) -> dict:
    """Lo que enseña el panel: elección y campos no secretos; de los secretos solo si están definidos."""
    vacio = {"almacen": "", "bunny": {}, "drive": {}, "aviso": ""}
    try:
        elegido = ficha.cargar(perfil).almacen_guias
        a = claves.ajustes_de(perfil)
    except (ficha.FichaInvalida, claves.ClavesInvalidas, OSError, ValueError):
        return {**vacio, "aviso": "No se ha podido leer la configuración de este perfil."}
    return {
        "almacen": elegido,
        "bunny": {
            "zona": a.bunny_storage_zona,
            "url_publica": a.bunny_url_publica,
            "region": a.bunny_storage_region,
            "carpeta": a.bunny_storage_carpeta,
            "clave_definida": bool(a.bunny_storage_clave),
        },
        "drive": {
            "carpeta_id": a.drive_carpeta_id,
            "cuenta_definida": bool(a.drive_cuenta_servicio),
            "cuenta_ruta": a.drive_cuenta_servicio,
        },
        "aviso": "",
    }


def _texto(datos: dict, campo: str) -> str:
    return (datos.get(campo) or "").strip()


def _validar_bunny(datos: dict, a) -> tuple[dict[str, str | None], list[str]]:
    errores: list[str] = []
    zona, url = _texto(datos, "bunny_zona"), _texto(datos, "bunny_url_publica")
    region, carpeta = _texto(datos, "bunny_region"), _texto(datos, "bunny_carpeta")
    clave = _texto(datos, "bunny_clave")
    if not zona:
        errores.append("Falta el nombre de la zona de Bunny.")
    elif not _SEGMENTO.match(zona):
        errores.append(
            "El nombre de la zona de Bunny solo admite letras, números, punto, guion y guion bajo."
        )
    if not url:
        errores.append("Falta la URL pública de Bunny.")
    elif not url.lower().startswith("https://") or len(url) <= len("https://"):
        errores.append("La URL pública de Bunny debe empezar por https://")
    if not clave and not a.bunny_storage_clave:
        errores.append("Falta la clave de acceso de la zona de Bunny.")
    try:
        host_de(region)
    except almacenes.ErrorDeSubida:
        errores.append("La región de Bunny no es un código (p. ej. ny) ni un host válido.")
    try:
        _carpeta(carpeta)
    except almacenes.ErrorDeSubida:
        errores.append(
            "La carpeta de Bunny no es válida: usa nombres separados por «/» sin caracteres raros."
        )
    cambios: dict[str, str | None] = {
        "BUNNY_STORAGE_ZONA": zona,
        "BUNNY_URL_PUBLICA": url.rstrip("/"),
        "BUNNY_STORAGE_REGION": region or None,
        "BUNNY_STORAGE_CARPETA": carpeta.strip("/") or None,
    }
    if clave:
        cambios["BUNNY_STORAGE_CLAVE"] = clave
    return cambios, errores


def _cuenta_en_json(texto: str) -> list[str]:
    """Errores del JSON pegado de la cuenta de servicio; sin citar su contenido."""
    try:
        datos = json.loads(texto)
    except ValueError:
        return ["El JSON de la cuenta de servicio de Drive no es un JSON válido."]
    faltan = [
        c
        for c in ("client_email", "private_key")
        if not isinstance(datos, dict) or not datos.get(c)
    ]
    return (
        [f"Al JSON de la cuenta de servicio le faltan los campos: {', '.join(faltan)}."]
        if faltan
        else []
    )


def _validar_drive(datos: dict, a, perfil: str) -> tuple[dict[str, str | None], str, list[str]]:
    """(cambios del env, JSON a guardar o «», errores)."""
    errores: list[str] = []
    carpeta_id, pegado = _texto(datos, "drive_carpeta_id"), _texto(datos, "drive_cuenta_json")
    ruta = _texto(datos, "drive_cuenta_ruta")
    if not carpeta_id:
        errores.append("Falta el id de la carpeta de Drive.")
    elif not _ID_CARPETA.match(carpeta_id):
        errores.append("El id de la carpeta de Drive no es válido.")
    cambios: dict[str, str | None] = {"DRIVE_CARPETA_ID": carpeta_id}
    if pegado:
        errores += _cuenta_en_json(pegado)
        cambios["DRIVE_CUENTA_SERVICIO"] = str(ficha.carpeta(perfil) / FICHERO_CUENTA)
    elif ruta:
        try:
            cargar_cuenta(ruta)
        except almacenes.AlmacenIncompleto:
            errores.append(
                "La ruta de la cuenta de servicio no apunta a un JSON válido de cuenta de servicio."
            )
        cambios["DRIVE_CUENTA_SERVICIO"] = ruta
    elif not a.drive_cuenta_servicio:
        errores.append(
            "Falta la cuenta de servicio de Drive: pega su JSON o indica la ruta del fichero."
        )
    return cambios, pegado, errores


def _escribir_privado(destino: Path, contenido: str) -> None:
    descriptor, temporal = tempfile.mkstemp(dir=destino.parent, prefix=f".{destino.name}.")
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as f:
            f.write(contenido)
        os.replace(temporal, destino)
    except BaseException:
        Path(temporal).unlink(missing_ok=True)
        raise


@contextmanager
def restaurando(*rutas: Path) -> Iterator[None]:
    """Si el bloque lanza, devuelve cada fichero a su contenido y permisos anteriores (o lo borra si no existía)."""
    antes: list[tuple[Path, bytes | None, int]] = []
    for r in rutas:
        existe = r.is_file()
        antes.append(
            (r, r.read_bytes() if existe else None, r.stat().st_mode & 0o777 if existe else 0)
        )
    try:
        yield
    except BaseException:
        for r, datos, modo in antes:
            try:
                if datos is None:
                    r.unlink(missing_ok=True)
                elif not r.is_file() or r.read_bytes() != datos:
                    descriptor, temporal = tempfile.mkstemp(dir=r.parent, prefix=f".{r.name}.")
                    with os.fdopen(descriptor, "wb") as f:
                        f.write(datos)
                    os.chmod(temporal, modo)
                    os.replace(temporal, r)
            except OSError:
                log.exception("No se pudo restaurar %s tras un fallo al guardar", r.name)
        raise


def _fijar_almacen(perfil: str, almacen: str) -> None:
    """Pone (o quita, si es vacío) `almacen_guias` en el `perfil.toml` respetando el resto del fichero."""
    ruta = ficha.fichero("perfil.toml", perfil)
    lineas = ruta.read_text(encoding="utf-8").splitlines()
    nueva = f'almacen_guias = "{almacen}"' if almacen else None
    resto = [l for l in lineas if not _LINEA_ALMACEN.match(l)]
    if nueva is not None:
        existente = next((i for i, l in enumerate(lineas) if _LINEA_ALMACEN.match(l)), None)
        if existente is not None:
            resto = (
                lineas[:existente]
                + [nueva]
                + [l for l in lineas[existente + 1 :] if not _LINEA_ALMACEN.match(l)]
            )
        else:
            tabla = next((i for i, l in enumerate(resto) if l.lstrip().startswith("[")), len(resto))
            resto.insert(tabla, nueva)
    texto = "\n".join(resto) + "\n"
    if tomllib.loads(texto).get("almacen_guias", "") != almacen:
        raise ficha.FichaInvalida("No se pudo escribir almacen_guias en el perfil.toml")
    modo = ruta.stat().st_mode & 0o777
    _escribir_privado(ruta, texto)
    ruta.chmod(modo)


def guardar(perfil: str, datos: dict) -> None:
    """Valida y guarda la elección y los campos del almacén elegido; `ConfiguracionInvalida` si algo falla.

    Un secreto vacío no sobrescribe el que ya hay. Los campos del almacén no elegido se ignoran."""
    elegido = _texto(datos, "almacen").lower()
    if elegido not in ("", *ficha.ALMACENES_GUIAS):
        raise ConfiguracionInvalida(["El almacén elegido no es válido."])
    cambios: dict[str, str | None] = {}
    cuenta_json = ""
    if elegido:
        try:
            a = claves.ajustes_de(perfil)
        except (claves.ClavesInvalidas, OSError):
            raise ConfiguracionInvalida(
                ["No se puede leer el env del perfil (comprueba que tiene permisos 600)."]
            ) from None
        if elegido == "bunny":
            cambios, errores = _validar_bunny(datos, a)
        else:
            cambios, cuenta_json, errores = _validar_drive(datos, a, perfil)
        if errores:
            raise ConfiguracionInvalida(errores)
    cuenta = ficha.carpeta(perfil) / FICHERO_CUENTA
    with (
        _CERROJO,
        restaurando(cuenta, claves.ruta_env(perfil), ficha.fichero("perfil.toml", perfil)),
    ):
        if cuenta_json:
            _escribir_privado(cuenta, cuenta_json)  # nace con 600
        if cambios:
            claves.guardar_claves(perfil, cambios)  # bloquea y escribe el env con 600
        _fijar_almacen(perfil, elegido)
    log.warning(
        "Almacén de guías de %s cambiado desde el panel: %s (campos: %s)",
        perfil,
        elegido or "ninguno",
        ", ".join(cambios) or "-",
    )


def probar(perfil: str, cliente: httpx.Client | None = None) -> tuple[bool, str]:
    """Sube y borra un PDF diminuto en el almacén guardado. Devuelve (éxito, mensaje sin secretos)."""
    try:
        nombre = almacenes.nombre_elegido(perfil)
        if not nombre:
            return False, "Este perfil no tiene almacén de guías elegido."
        almacen = almacenes.construir(nombre, claves.ajustes_de(perfil), cliente)
    except almacenes.AlmacenIncompleto as e:
        return False, str(e)
    except (ficha.FichaInvalida, claves.ClavesInvalidas, OSError):
        return False, "No se puede leer la configuración del perfil."
    fichero = f"prueba-conexion-{secrets.token_hex(4)}.pdf"
    try:
        with tempfile.TemporaryDirectory() as carpeta:
            pdf = Path(carpeta) / fichero
            pdf.write_bytes(PDF_DE_PRUEBA)
            almacen.subir(pdf, fichero)
    except (almacenes.ErrorDeSubida, almacenes.AlmacenIncompleto) as e:
        return False, f"La subida de prueba ha fallado: {e}"
    except OSError:
        return False, "No se pudo leer un fichero necesario para la prueba."
    try:
        almacen.borrar(fichero)
    except (almacenes.ErrorDeSubida, almacenes.AlmacenIncompleto) as e:
        return True, f"La subida funciona, pero no se pudo borrar el PDF de prueba ({fichero}): {e}"
    return True, "Conexión correcta: se ha subido y borrado un PDF de prueba."
