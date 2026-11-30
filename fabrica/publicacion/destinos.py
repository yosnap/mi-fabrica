"""A qué cuentas de SocialBu o Linkpost publica cada perfil: `destinos.toml` de su ficha.

Las cuentas se identifican por (tipo, nombre), no por id. El fichero tiene una tabla por formato
(`carrusel`, `reel`, `short`) y, dentro, una lista de cuentas por red:

    servicio = "socialbu"  # opcional: "socialbu" (por defecto) o "linkpost"

    [carrusel]
    instagram = [["instagram.api", "mi_cuenta"]]

Con Linkpost, el tipo de cuenta es su `platform` (instagram, tiktok, youtube, linkedin, x, facebook...).

Sin fichero, incompleto o sin la clave del servicio elegido en el perfil, ese perfil no publica: nunca recae
en las cuentas ni en la clave de otro perfil."""

import tomllib

from fabrica.perfiles import ficha
from fabrica.perfiles.claves import ajustes_de

FORMATOS = ("carrusel", "reel", "short")
# Servicios de publicación conocidos; sin `servicio` en el fichero se asume SocialBu.
SERVICIOS = ("socialbu", "linkpost")
SERVICIO_POR_DEFECTO = "socialbu"
NOMBRE_FICHERO = "destinos.toml"

Destinos = dict[str, list[tuple[str, str]]]


class SinDestinos(Exception):
    """El perfil no tiene destinos válidos o clave de SocialBu: no se publica nada."""


class ServicioDesconocido(SinDestinos):
    """`servicio` de destinos.toml no es uno de los admitidos."""


def _cuentas(red: object, bruto: object, formato: str, perfil: str) -> list[tuple[str, str]]:
    cuentas = bruto if isinstance(bruto, list) else []
    validas = [
        (c[0], c[1])
        for c in cuentas
        if isinstance(c, list) and len(c) == 2 and all(isinstance(x, str) and x for x in c)
    ]
    if not validas or len(validas) != len(cuentas):
        raise SinDestinos(
            f"{NOMBRE_FICHERO} de {perfil}: [{formato}] {red} necesita cuentas [tipo, nombre]"
        )
    return validas


def _leer(perfil: str) -> dict:
    ruta = ficha.fichero(NOMBRE_FICHERO, perfil)
    if not ruta.is_file():
        raise SinDestinos(
            f"El perfil {perfil} no tiene {NOMBRE_FICHERO}: no publica en ningún servicio"
        )
    try:
        datos = tomllib.loads(ruta.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as e:
        raise SinDestinos(f"{NOMBRE_FICHERO} de {perfil} no es válido: {e}") from None
    servicio = datos.get("servicio", SERVICIO_POR_DEFECTO)
    if servicio not in SERVICIOS:
        raise ServicioDesconocido(
            f"{NOMBRE_FICHERO} de {perfil}: servicio {servicio!r} desconocido. "
            f"Admitidos: {', '.join(SERVICIOS)}"
        )
    return datos


def servicio_de(perfil: str) -> str:
    """Servicio de publicación del perfil (`socialbu` si el fichero no dice otro)."""
    return _leer(perfil).get("servicio", SERVICIO_POR_DEFECTO)


def destinos_de(perfil: str, formato: str) -> Destinos:
    """Redes y cuentas del formato (`carrusel`, `reel` o `short`) para el perfil."""
    if formato not in FORMATOS:
        raise ValueError(f"Formato desconocido: {formato!r}")
    datos = _leer(perfil)
    faltan = [f for f in FORMATOS if not isinstance(datos.get(f), dict) or not datos[f]]
    if faltan:
        raise SinDestinos(
            f"{NOMBRE_FICHERO} de {perfil} está incompleto: faltan {', '.join(faltan)}"
        )
    return {red: _cuentas(red, cuentas, formato, perfil) for red, cuentas in datos[formato].items()}


def motivo_sin_servicio(perfil: str) -> str | None:
    """Por qué el perfil no puede publicar (sin destinos, servicio desconocido, sin clave); None si puede."""
    try:
        for formato in FORMATOS:
            destinos_de(perfil, formato)
        clave_de(perfil)
    except SinDestinos as e:
        return str(e)
    return None


def clave_de(perfil: str) -> str:
    """Clave del servicio de publicación que el perfil tiene elegido."""
    return (
        clave_linkpost_de(perfil)
        if servicio_de(perfil) == "linkpost"
        else clave_socialbu_de(perfil)
    )


def clave_linkpost_de(perfil: str) -> str:
    """Clave de Linkpost del perfil; sin ella no se publica."""
    clave = ajustes_de(perfil).linkpost_api_key
    if not clave:
        raise SinDestinos(f"El perfil {perfil} no tiene LINKPOST_API_KEY en su env: no publica")
    return clave


def clave_socialbu_de(perfil: str) -> str:
    """Clave de SocialBu del perfil; sin ella no se publica."""
    clave = ajustes_de(perfil).socialbu_api_key
    if not clave:
        raise SinDestinos(f"El perfil {perfil} no tiene SOCIALBU_API_KEY en su env: no publica")
    return clave
