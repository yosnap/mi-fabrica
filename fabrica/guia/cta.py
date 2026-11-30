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
ENLACE_ESTIMADO = 100  # caracteres que se reservan para la URL al ajustar el límite de una red
PENDIENTE = "(enlace de la guía, se añade al aprobar)"
_SOLO_ETIQUETAS = re.compile(r"(\s*#\w+)+\s*")
_SOLO_ENLACE = re.compile(r"\s*https?://\S+\s*")


def linea_de(red: str) -> str:
    return LINEA_INSTAGRAM if red == "instagram" else LINEA_ENLACE


def tiene_cta(texto: str) -> bool:
    return MARCADOR_ENLACE in texto or MARCADOR_CTA in texto


def _recortar(texto: str, hueco: int) -> str:
    if len(texto) <= hueco:
        return texto
    partes = texto[: max(hueco - 1, 0)].rsplit(None, 1)
    return (partes[0].rstrip() if partes else "") + "…"


def _separar_cola(texto: str) -> tuple[str, str]:
    """(cuerpo, cola): la cola son las últimas líneas de hashtags o de enlace suelto, que no se tocan."""
    lineas = texto.rstrip().split("\n")
    corte = len(lineas)
    while corte > 0 and (
        _SOLO_ETIQUETAS.fullmatch(lineas[corte - 1]) or _SOLO_ENLACE.fullmatch(lineas[corte - 1])
    ):
        corte -= 1
    return "\n".join(lineas[:corte]).rstrip(), "\n".join(lineas[corte:])


def con_cta(red: str, texto: str, limite: int | None = None) -> str:
    """El texto con la línea de la guía de su red; si ya la lleva, no cambia.

    La línea va antes de la cola (hashtags o enlace del artículo), que se conserva intacta. Con
    `limite`, se recorta el cuerpo para que quepan la cola y la línea (con una URL estimada)."""
    if tiene_cta(texto):
        return texto
    linea = linea_de(red)
    cuerpo, cola = _separar_cola(texto)
    if limite:
        ocupa = len(linea) - len(MARCADOR_ENLACE) * (MARCADOR_ENLACE in linea) + ENLACE_ESTIMADO
        cuerpo = _recortar(cuerpo, limite - ocupa - len(cola) - 4)
    partes = [p for p in (cuerpo, linea, cola) if p]
    return "\n\n".join(partes)


def _quitar_lineas(texto: str) -> str:
    lineas = [x for x in texto.split("\n") if MARCADOR_ENLACE not in x and MARCADOR_CTA not in x]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lineas)).strip()


def _ajustar_al_limite(texto: str, url: str, limite: int) -> str:
    """Con la URL real, recorta el cuerpo (nunca la línea de la guía ni lo que va detrás) si pasa."""
    exceso = len(texto.replace(MARCADOR_ENLACE, url).replace(MARCADOR_CTA, "")) - limite
    if exceso <= 0:
        return texto
    lineas = texto.split("\n")
    i = next(n for n, x in enumerate(lineas) if MARCADOR_ENLACE in x or MARCADOR_CTA in x)
    cuerpo = "\n".join(lineas[:i]).rstrip()
    resto = "\n".join(lineas[i:])
    return "\n\n".join(p for p in (_recortar(cuerpo, len(cuerpo) - exceso - 2), resto) if p)


def resolver(texto: str, url: str | None, limite: int | None = None) -> str:
    """Texto final: con URL se sustituyen los marcadores (y se respeta `limite`); sin ella se quita la línea."""
    if not tiene_cta(texto):
        return texto
    if not url:
        return _quitar_lineas(texto)
    if limite:
        texto = _ajustar_al_limite(texto, url, limite)
    return texto.replace(MARCADOR_ENLACE, url).replace(MARCADOR_CTA, "")


def vista_previa(texto: str, guia: dict | None, limite: int | None = None) -> str:
    """Lo que ve el panel: antes de aprobar (sin intento de subida) avisa de que el enlace llegará."""
    if guia is None:
        return texto.replace(MARCADOR_ENLACE, PENDIENTE).replace(MARCADOR_CTA, "")
    return resolver(texto, guia.get("url"), limite)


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
    from fabrica.estaciones.textos_redes import LIMITES

    url = guia["url"] if guia else None
    return {red: resolver(texto, url, LIMITES.get(red)) for red, texto in textos.items()}


def para_aviso(textos: dict[str, str]) -> dict[str, str]:
    """Los textos de una entrega con guía tal como se verán al aprobar, para el aviso de revisión."""
    from fabrica.estaciones.textos_redes import LIMITES

    return {r: vista_previa(con_cta(r, t, LIMITES.get(r)), None) for r, t in textos.items()}
