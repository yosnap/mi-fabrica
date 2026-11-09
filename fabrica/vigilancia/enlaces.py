"""Cuentas de TikTok que enlazan los canales de YouTube ya vigilados.

Quien enseña IA en YouTube suele dejar su TikTok en la descripción del canal o de sus vídeos. Es una
fuente gratuita que no depende de ningún buscador. Cada cuenta se comprueba con sus vídeos reales
antes de proponerla, y el motivo cuenta quién la enlaza (un hecho, no una opinión del modelo).
"""

import logging
from collections.abc import Callable

from fabrica.vigilancia.cuentas_web import resumen_actividad, usuarios_en_texto
from fabrica.vigilancia.modelos import Candidato, Competidor, ErrorFuente, Pieza

log = logging.getLogger("fabrica.enlaces")

MAX_PROPUESTAS = 10
VIDEOS_A_COMPROBAR = 5

TextosDeCanal = Callable[[str], str]
PiezasTikTok = Callable[[str, int], list[Pieza]]


def tiktok_enlazados(
    canales: list[Competidor],
    textos_de: TextosDeCanal,
    piezas_tiktok: PiezasTikTok,
    conocidos: set[str],
) -> tuple[list[tuple[Candidato, str]], list[str]]:
    """Devuelve (cuentas nuevas y vivas con su motivo, fallos). Una fuente rota no tumba las demás."""
    fallos: list[str] = []
    enlazadas: dict[str, tuple[str, list[str]]] = {}
    for canal in canales:
        try:
            usuarios = usuarios_en_texto("tiktok", textos_de(canal.identificador))
        except ErrorFuente as e:
            fallos.append(f"{canal.nombre}: {e}")
            continue
        for usuario in usuarios:
            _, quienes = enlazadas.setdefault(usuario.lower(), (usuario, []))
            quienes.append(canal.nombre)

    propuestas: list[tuple[Candidato, str]] = []
    for clave, (usuario, quienes) in enlazadas.items():
        if clave in conocidos or len(propuestas) >= MAX_PROPUESTAS:
            continue
        try:
            piezas = piezas_tiktok(usuario, VIDEOS_A_COMPROBAR)
        except ErrorFuente as e:
            log.info("Cuenta de TikTok enlazada descartada (@%s): %s", usuario, e)
            continue
        if not piezas:
            continue
        candidato = Candidato(
            plataforma="tiktok",
            identificador=clave,
            nombre=f"@{usuario}",
            url=f"https://www.tiktok.com/@{usuario}",
            descripcion=resumen_actividad(piezas),
        )
        motivo = f"La enlaza {', '.join(quienes[:3])} en YouTube, que ya vigilas. {candidato.descripcion}."
        propuestas.append((candidato, motivo))
    return propuestas, fallos
