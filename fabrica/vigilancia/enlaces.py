"""Cuentas de TikTok, X e Instagram que enlazan los canales de YouTube ya vigilados.

Quien enseña IA en YouTube suele dejar sus otras redes en la descripción del canal o de sus vídeos.
Es una fuente gratuita que no depende de ningún buscador. Las de TikTok se comprueban con sus vídeos
reales antes de proponerlas; las de X e Instagram aún no se pueden leer, así que se proponen tal cual
y el motivo cuenta quién las enlaza (un hecho, no una opinión del modelo).
"""

import logging
from collections.abc import Callable

from fabrica.vigilancia.cuentas_web import URL_CUENTA, resumen_actividad, usuarios_en_texto
from fabrica.vigilancia.modelos import Candidato, Competidor, ErrorFuente, Pieza

log = logging.getLogger("fabrica.enlaces")

MAX_PROPUESTAS_POR_RED = 10
VIDEOS_A_COMPROBAR = 5
REDES = ("tiktok", "x", "instagram")

TextosDeCanal = Callable[[str], str]
PiezasTikTok = Callable[[str, int], list[Pieza]]


def _enlazadas(
    canales: list[Competidor], textos_de: TextosDeCanal, fallos: list[str]
) -> dict[str, dict[str, tuple[str, list[str]]]]:
    """Por red y usuario (en minúsculas): el nombre como se escribió y los canales que lo enlazan."""
    por_red: dict[str, dict[str, tuple[str, list[str]]]] = {red: {} for red in REDES}
    for canal in canales:
        try:
            texto = textos_de(canal.identificador)
        except ErrorFuente as e:
            fallos.append(f"{canal.nombre}: {e}")
            continue
        for red in REDES:
            for usuario in usuarios_en_texto(red, texto):
                _, quienes = por_red[red].setdefault(usuario.lower(), (usuario, []))
                quienes.append(canal.nombre)
    return por_red


def cuentas_enlazadas(
    canales: list[Competidor],
    textos_de: TextosDeCanal,
    piezas_tiktok: PiezasTikTok | None,
    conocidos: dict[str, set[str]],
) -> tuple[list[tuple[Candidato, str]], list[str]]:
    """Devuelve (cuentas nuevas con su motivo, fallos). Una fuente rota no tumba las demás.

    Sin `piezas_tiktok` (TikTok desactivado) se omiten las cuentas de esa red.
    """
    fallos: list[str] = []
    por_red = _enlazadas(canales, textos_de, fallos)
    propuestas: list[tuple[Candidato, str]] = []
    for red in REDES:
        if red == "tiktok" and piezas_tiktok is None:
            continue
        nuevas = 0
        for clave, (usuario, quienes) in por_red[red].items():
            if clave in conocidos.get(red, set()) or nuevas >= MAX_PROPUESTAS_POR_RED:
                continue
            descripcion = ""
            if red == "tiktok":
                assert piezas_tiktok is not None
                try:
                    piezas = piezas_tiktok(usuario, VIDEOS_A_COMPROBAR)
                except ErrorFuente as e:
                    log.info("Cuenta de TikTok enlazada descartada (@%s): %s", usuario, e)
                    continue
                if not piezas:
                    continue
                descripcion = resumen_actividad(piezas)
            candidato = Candidato(
                plataforma=red,
                identificador=clave,
                nombre=f"@{usuario}",
                url=URL_CUENTA[red].format(usuario),
                descripcion=descripcion,
            )
            motivo = f"La enlaza {', '.join(quienes[:3])} en YouTube, que ya vigilas."
            if descripcion:
                motivo += f" {descripcion}."
            propuestas.append((candidato, motivo))
            nuevas += 1
    return propuestas, fallos
