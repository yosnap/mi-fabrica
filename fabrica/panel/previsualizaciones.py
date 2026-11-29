"""Maquetas aproximadas de cómo se verá cada publicación en su red.

Todo es HTML y CSS del propio panel: ni se llama a ninguna red ni se carga nada de fuera. El texto de una
publicación es contenido no fiable, así que aquí solo se trocea en segmentos (texto, mención, etiqueta) y
la plantilla los escapa; nunca se construye HTML con él.
"""

import logging
import re
from dataclasses import dataclass, field

from fabrica.publicacion import destinos

log = logging.getLogger("fabrica.panel")

# Plantilla de cada red; cualquier otra red usa la tarjeta genérica con su nombre.
PLANTILLAS = {
    "x": "parciales/previa-x.html",
    "instagram": "parciales/previa-instagram.html",
    "facebook": "parciales/previa-facebook.html",
    "linkedin": "parciales/previa-linkedin.html",
    "youtube": "parciales/previa-video.html",
    "tiktok": "parciales/previa-video.html",
}
GENERICA = "parciales/previa-generica.html"
NOMBRES = {
    "x": "X",
    "instagram": "Instagram",
    "facebook": "Facebook",
    "linkedin": "LinkedIn",
    "youtube": "YouTube",
    "tiktok": "TikTok",
}
# Cuántos caracteres del texto enseña cada red antes de cortarlo.
LIMITES = {
    "x": 280,
    "instagram": 125,
    "facebook": 240,
    "linkedin": 210,
    "youtube": 100,
    "tiktok": 150,
}
LIMITE_GENERICO = 200
# Redes cuyo identificador público lleva arroba.
CON_ARROBA = {"x", "instagram", "tiktok"}
IMAGENES = ("carrusel", "carrusel_reel", "miniatura_A", "miniatura_B")
# Qué imagen representa a la publicación, por orden de preferencia, según su formato.
PREFERENCIA = {
    "carrusel": ("carrusel", "carrusel_reel", "miniatura_A", "miniatura_B"),
    "reel": ("carrusel_reel", "miniatura_A", "miniatura_B", "carrusel"),
}
TOKEN = re.compile(r"(?<![\w@#])([@#])(\w{1,50})", re.UNICODE)


@dataclass(frozen=True)
class Medio:
    url: str
    alt: str


@dataclass
class Maqueta:
    red: str
    nombre_red: str
    formato: str
    estado: str
    plantilla: str
    perfil: str
    handle: str
    avatar: str | None
    segmentos: list[tuple[str, str]]
    titulo: list[tuple[str, str]] = field(default_factory=list)
    medio: Medio | None = None
    vertical: bool = False
    caracteres: int = 0
    recortado: bool = False


def recortar(texto: str, limite: int) -> tuple[str, bool]:
    """Corta en `limite` caracteres sin partir la última palabra, con puntos suspensivos."""
    texto = texto.strip()
    if len(texto) <= limite:
        return texto, False
    corte = texto[:limite]
    if not texto[limite].isspace() and " " in corte:
        corte = corte.rsplit(" ", 1)[0]
    return corte.rstrip() + "…", True


def segmentos(texto: str) -> list[tuple[str, str]]:
    """Trozos `(tipo, texto)` con tipo `texto`, `mencion` o `etiqueta`. Sin HTML ni enlaces."""
    salida: list[tuple[str, str]] = []
    pos = 0
    for m in TOKEN.finditer(texto):
        if m.start() > pos:
            salida.append(("texto", texto[pos : m.start()]))
        salida.append(("mencion" if m.group(1) == "@" else "etiqueta", m.group(0)))
        pos = m.end()
    if pos < len(texto):
        salida.append(("texto", texto[pos:]))
    return salida


def elegir_medio(red: str, formato: str, archivos: list[dict], base: str) -> Medio | None:
    """La imagen o el fotograma que acompaña a la publicación; nunca el vídeo.

    `base` es la ruta de archivos de la corrida en el panel, que ya comprueba el perfil de cada fichero.
    """
    clave = "reel" if red in ("youtube", "tiktok") or formato in ("reel", "short") else "carrusel"
    orden = PREFERENCIA[clave]
    por_tipo = {t: [a for a in archivos if a["tipo"] == t] for t in IMAGENES}
    for tipo in (*orden, *IMAGENES):
        if por_tipo[tipo]:
            elegido = por_tipo[tipo][0]
            return Medio(
                f"{base}/{elegido['id']}", f"Imagen de la corrida: {tipo.replace('_', ' ')}"
            )
    return None


def _cuenta(perfil: str, red: str, formato: str) -> str:
    """Nombre de la cuenta de la red en los destinos del perfil; vacío si no está configurada."""
    for f in dict.fromkeys((formato, *destinos.FORMATOS)):
        if f not in destinos.FORMATOS:
            continue
        try:
            cuentas = destinos.destinos_de(perfil, f).get(red)
        except (destinos.SinDestinos, OSError, ValueError) as e:
            log.debug("Sin destinos para la maqueta de %s: %s", perfil, e)
            return ""
        if cuentas:
            return cuentas[0][1]
    return ""


def _handle(red: str, cuenta: str) -> str:
    if not cuenta:
        return ""
    return "@" + cuenta.lstrip("@") if red in CON_ARROBA else cuenta


def maqueta(
    publicacion: dict,
    archivos: list[dict],
    run_id: str,
    base: str,
    perfil: str,
    nombre_perfil: str,
    avatar: str | None,
) -> Maqueta:
    red = str(publicacion["red"] or "").lower()
    formato = str(publicacion["formato"] or "")
    texto = str(publicacion["texto"] or "")
    limite = LIMITES.get(red, LIMITE_GENERICO)
    titulo: list[tuple[str, str]] = []
    if red == "youtube":
        # En YouTube lo que se ve es el título: la primera línea del texto.
        primera = texto.strip().partition("\n")[0]
        corto, cortado = recortar(primera, limite)
        titulo, cuerpo = segmentos(corto), ""
    else:
        cuerpo, cortado = recortar(texto, limite)
    return Maqueta(
        red=red,
        nombre_red=NOMBRES.get(red) or red.capitalize() or "Red",
        formato=formato,
        estado=str(publicacion["estado"] or ""),
        plantilla=PLANTILLAS.get(red, GENERICA),
        perfil=nombre_perfil,
        handle=_handle(red, _cuenta(perfil, red, formato)),
        avatar=avatar,
        segmentos=segmentos(cuerpo),
        titulo=titulo,
        medio=elegir_medio(red, formato, archivos, f"{base}/corridas/{run_id}/archivos"),
        vertical=red == "tiktok" or formato in ("reel", "short"),
        caracteres=len(texto),
        recortado=cortado,
    )


def maquetas(datos: dict, perfil: str, base: str, nombre_perfil: str, logo: bool) -> list[Maqueta]:
    """Una maqueta por publicación de la corrida, en el mismo orden que la lista."""
    avatar = f"{base}/logo" if logo else None
    return [
        maqueta(p, datos["archivos"], datos["id"], base, perfil, nombre_perfil, avatar)
        for p in datos["publicaciones"]
    ]
