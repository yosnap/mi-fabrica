"""Maquetas aproximadas de cómo se verá cada publicación en su red.

Todo es HTML y CSS del propio panel: ni se llama a ninguna red ni se carga nada de fuera. El texto de una
publicación es contenido no fiable, así que aquí solo se trocea en segmentos (texto, mención, etiqueta) y
la plantilla los escapa; nunca se construye HTML con él.
"""

import logging
import re
import unicodedata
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
# Una dirección se deja como texto; una mención o etiqueta no puede ir pegada a una palabra ni a una barra.
TOKEN = re.compile(
    r"(?P<url>(?:https?://|www\.)\S+)|(?<![\w@#/])(?P<marca>[@#])\w{1,50}",
    re.UNICODE,
)
ZWJ = "\u200d"
# Caracteres que continúan al anterior: unirlos o cortarlos de él parte un emoji o una letra con acento.
CONTINUACION = {ZWJ, "\ufe0e", "\ufe0f", *(chr(c) for c in range(0x1F3FB, 0x1F400))}
PUNTOS = ".…"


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
    solo_video: bool = False


def _corte_seguro(texto: str, limite: int) -> int:
    """Retrocede hasta una posición que no parta un emoji unido ni un carácter combinado."""
    while limite > 0 and (
        texto[limite] in CONTINUACION
        or texto[limite - 1] == ZWJ
        or unicodedata.combining(texto[limite])
    ):
        limite -= 1
    return limite


def recortar(texto: str, limite: int) -> tuple[str, bool]:
    """Corta en `limite` caracteres sin partir la última palabra, con puntos suspensivos."""
    texto = texto.strip()
    if len(texto) <= limite:
        return texto, False
    limite = _corte_seguro(texto, limite)
    corte = texto[:limite]
    if not texto[limite].isspace():
        espacios = list(re.finditer(r"\s", corte))
        if espacios:
            corte = corte[: espacios[-1].start()]
    # Si el texto ya acababa en puntos, no se acumulan con los suspensivos.
    return corte.rstrip().rstrip(PUNTOS).rstrip() + "…", True


def segmentos(texto: str) -> list[tuple[str, str]]:
    """Trozos `(tipo, texto)` con tipo `texto`, `mencion` o `etiqueta`. Sin HTML ni enlaces."""
    salida: list[tuple[str, str]] = []
    pos = 0
    for m in TOKEN.finditer(texto):
        if m.group("url"):
            continue
        if m.start() > pos:
            salida.append(("texto", texto[pos : m.start()]))
        salida.append(("mencion" if m.group("marca") == "@" else "etiqueta", m.group(0)))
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
            nombre = NOMBRES.get(red) or red.capitalize() or "Red"
            return Medio(
                f"{base}/{elegido['id']}",
                f"Imagen de la corrida para {nombre}, {formato}: {tipo.replace('_', ' ')}",
            )
    return None


class Cuentas:
    """Cuentas de cada red según los destinos del perfil; cada formato se lee una sola vez por petición."""

    def __init__(self, perfil: str) -> None:
        self.perfil = perfil
        self._por_formato: dict[str, destinos.Destinos] = {}

    def _destinos(self, formato: str) -> destinos.Destinos:
        if formato not in self._por_formato:
            try:
                self._por_formato[formato] = destinos.destinos_de(self.perfil, formato)
            except (destinos.SinDestinos, OSError, ValueError) as e:
                log.debug("Sin destinos para la maqueta de %s: %s", self.perfil, e)
                self._por_formato[formato] = {}
        return self._por_formato[formato]

    def de(self, red: str, formato: str) -> str:
        """Cuenta de la red en el formato de la publicación; vacía si ese formato no la tiene."""
        if formato not in destinos.FORMATOS:
            return ""
        cuentas = self._destinos(formato).get(red)
        return cuentas[0][1] if cuentas else ""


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
    cuentas: Cuentas | None = None,
) -> Maqueta:
    red = str(publicacion["red"] or "").lower()
    formato = str(publicacion["formato"] or "")
    texto = str(publicacion["texto"] or "")
    limite = LIMITES.get(red, LIMITE_GENERICO)
    titulo: list[tuple[str, str]] = []
    if red == "youtube":
        # En YouTube lo que se ve es el título: la primera línea del texto.
        primera, _, resto = texto.strip().partition("\n")
        corto, cortado = recortar(primera, limite)
        if resto.strip() and not cortado:
            # Las líneas siguientes no se ven: se avisa de que el texto sigue.
            corto, cortado = corto.rstrip(PUNTOS) + "…", True
        titulo, cuerpo = segmentos(corto), ""
    else:
        cuerpo, cortado = recortar(texto, limite)
    medio = elegir_medio(red, formato, archivos, f"{base}/corridas/{run_id}/archivos")
    return Maqueta(
        red=red,
        nombre_red=NOMBRES.get(red) or red.capitalize() or "Red",
        formato=formato,
        estado=str(publicacion["estado"] or ""),
        plantilla=PLANTILLAS.get(red, GENERICA),
        perfil=nombre_perfil,
        handle=_handle(red, (cuentas or Cuentas(perfil)).de(red, formato)),
        avatar=avatar,
        segmentos=segmentos(cuerpo),
        titulo=titulo,
        medio=medio,
        vertical=red == "tiktok" or formato in ("reel", "short"),
        caracteres=len(texto),
        recortado=cortado,
        solo_video=not medio and any(a["tipo"] == "reel" for a in archivos),
    )


def maquetas(datos: dict, perfil: str, base: str, nombre_perfil: str, logo: bool) -> list[Maqueta]:
    """Una maqueta por publicación de la corrida, en el mismo orden; la que falle se omite y se registra."""
    avatar = f"{base}/logo" if logo else None
    cuentas = Cuentas(perfil)
    salida: list[Maqueta] = []
    for p in datos["publicaciones"]:
        try:
            salida.append(
                maqueta(
                    p, datos["archivos"], datos["id"], base, perfil, nombre_perfil, avatar, cuentas
                )
            )
        except Exception:
            log.exception(
                "No se pudo preparar la maqueta de %s en la corrida %s", p.get("red"), datos["id"]
            )
    return salida
