"""Llamada a la acción de la guía en el texto de cada red.

Los textos se escriben antes de aprobar y el enlace público de la guía solo existe después de subirla.
Por eso el texto lleva marcadores y se resuelven al enviar y en la vista previa del panel:

- Instagram no lleva enlace: invita a comentar «GUÍA» para recibirla por mensaje privado.
- El resto de redes llevan una línea con el enlace público de la guía en la descripción.

Con enlace, el marcador se sustituye. Sin enlace (sin almacén o con la subida fallida) la línea de la
guía se quita entera, sin dejar ningún marcador."""

import re

from fabrica.estado import repositorio as repo

MARCADOR_ENLACE = "{enlace_guia}"
MARCADOR_CTA = "{cta_guia}"
PALABRA_CLAVE = "GUÍA"
LINEA_INSTAGRAM = (
    f"{MARCADOR_CTA}He preparado una guía con todo esto: coméntame {PALABRA_CLAVE} "
    "y te la paso por privado."
)
LINEA_ENLACE = f"Guía con todo esto: {MARCADOR_ENLACE}"
ENLACE_ESTIMADO = 60  # caracteres que se reservan para la URL al ajustar el límite de una red
PENDIENTE = "(enlace de la guía, se añade al aprobar)"
_SOLO_ETIQUETAS = re.compile(r"(\s*#\w+)+\s*")


def linea_de(red: str) -> str:
    return LINEA_INSTAGRAM if red == "instagram" else LINEA_ENLACE


def tiene_cta(texto: str) -> bool:
    return MARCADOR_ENLACE in texto or MARCADOR_CTA in texto


def _recortar(texto: str, hueco: int) -> str:
    if len(texto) <= hueco:
        return texto
    partes = texto[: max(hueco - 1, 0)].rsplit(None, 1)
    return (partes[0].rstrip() if partes else "") + "…"


def con_cta(red: str, texto: str, limite: int | None = None) -> str:
    """El texto con la línea de la guía de su red; si ya la lleva, no cambia.

    En Instagram va antes de la última línea de hashtags. Con `limite`, el cuerpo se recorta para
    que quepa la línea (con una URL estimada)."""
    if tiene_cta(texto):
        return texto
    linea = linea_de(red)
    if limite:
        ocupa = len(linea) - len(MARCADOR_ENLACE) * (MARCADOR_ENLACE in linea) + ENLACE_ESTIMADO
        texto = _recortar(texto, limite - ocupa - 2)
    lineas = texto.rstrip().split("\n")
    if red == "instagram" and lineas and _SOLO_ETIQUETAS.fullmatch(lineas[-1]):
        return "\n".join([*lineas[:-1], "", linea, "", lineas[-1]]).lstrip("\n")
    return f"{texto.rstrip()}\n\n{linea}"


def _quitar_lineas(texto: str) -> str:
    lineas = [x for x in texto.split("\n") if MARCADOR_ENLACE not in x and MARCADOR_CTA not in x]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lineas)).strip()


def resolver(texto: str, url: str | None) -> str:
    """Texto final: con URL se sustituyen los marcadores; sin ella se quita la línea de la guía."""
    if not tiene_cta(texto):
        return texto
    if not url:
        return _quitar_lineas(texto)
    return texto.replace(MARCADOR_ENLACE, url).replace(MARCADOR_CTA, "")


def vista_previa(texto: str, guia: dict | None) -> str:
    """Lo que ve el panel: antes de aprobar (sin intento de subida) avisa de que el enlace llegará."""
    if guia is None:
        return texto.replace(MARCADOR_ENLACE, PENDIENTE).replace(MARCADOR_CTA, "")
    return resolver(texto, guia.get("url"))


def anadir_cta(run_id: str) -> None:
    """Añade la línea de la guía a los textos pendientes de la entrega (carrusel y reel).

    Solo se llama cuando la entrega tiene guía; repetirlo no duplica nada."""
    from fabrica.estaciones.textos_redes import LIMITES

    for formato in ("carrusel", "reel"):
        for red, texto in repo.publicaciones_pendientes(run_id, formato).items():
            nuevo = con_cta(red, texto, LIMITES.get(red))
            if nuevo != texto:
                repo.guardar_texto_publicacion(run_id, red, formato, nuevo)


def resolver_todos(textos: dict[str, str], guia: dict | None) -> dict[str, str]:
    """Resuelve la línea de la guía de varios textos (red -> texto) con el enlace guardado."""
    url = guia["url"] if guia else None
    return {red: resolver(texto, url) for red, texto in textos.items()}


def para_aviso(textos: dict[str, str]) -> dict[str, str]:
    """Los textos de una entrega con guía tal como se verán al aprobar, para el aviso de revisión."""
    from fabrica.estaciones.textos_redes import LIMITES

    return {r: vista_previa(con_cta(r, t, LIMITES.get(r)), None) for r, t in textos.items()}
