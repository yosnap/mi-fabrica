"""Pictogramas SVG propios para los shorts explicativos: trazo uniforme, se colorean con `currentColor`.

Cada uno ocupa un lienzo de 200x200. El modelo elige por nombre; así la ilustración es siempre
coherente con la marca y no depende de que nadie dibuje nada de madrugada.
"""

PICTOGRAMAS: dict[str, str] = {
    "portatil": '<rect x="35" y="45" width="130" height="85" rx="8"/><path d="M15 150h170l-12-20H27z"/>',
    "movil": '<rect x="62" y="20" width="76" height="160" rx="14"/><path d="M90 160h20"/>',
    "terminal": '<rect x="20" y="35" width="160" height="130" rx="10"/><path d="M45 80l25 20-25 20M90 125h45"/>',
    "rama": (
        '<circle cx="60" cy="45" r="16"/><circle cx="60" cy="155" r="16"/><circle cx="145" cy="80" r="16"/>'
        '<path d="M60 61v78M145 96c0 30-40 25-75 50"/>'
    ),
    "cohete": (
        '<path d="M100 20c35 25 40 75 30 110H70c-10-35-5-85 30-110z"/><circle cx="100" cy="80" r="14"/>'
        '<path d="M70 130l-25 30 35-8M130 130l25 30-35-8"/>'
    ),
    "bombilla": (
        '<path d="M100 20a50 50 0 0 1 28 92c-6 6-8 14-8 22H80c0-8-2-16-8-22a50 50 0 0 1 28-92z"/>'
        '<path d="M82 150h36M88 168h24"/>'
    ),
    "engranaje": (
        '<circle cx="100" cy="100" r="28"/><circle cx="100" cy="100" r="58"/>'
        '<path d="M100 20v22M100 158v22M20 100h22M158 100h22M44 44l16 16M140 140l16 16M156 44l-16 16M60 140l-16 16"/>'
    ),
    "nube": '<path d="M55 150a35 35 0 0 1-5-70 50 50 0 0 1 97-8 38 38 0 0 1 3 78z"/>',
    "candado": '<rect x="45" y="90" width="110" height="80" rx="12"/><path d="M70 90V65a30 30 0 0 1 60 0v25M100 120v22"/>',
    "reloj": '<circle cx="100" cy="100" r="75"/><path d="M100 55v48l32 20"/>',
    "grafico": '<path d="M25 25v150h150"/><path d="M55 140v-30M90 140V80M125 140v-50M160 140V50"/>',
    "chat": '<path d="M30 35h140a10 10 0 0 1 10 10v85a10 10 0 0 1-10 10H90l-35 30v-30H30a10 10 0 0 1-10-10V45a10 10 0 0 1 10-10z"/><path d="M55 75h90M55 105h60"/>',
    "robot": (
        '<rect x="40" y="65" width="120" height="95" rx="16"/><path d="M100 65V35"/><circle cx="100" cy="28" r="8"/>'
        '<circle cx="75" cy="105" r="10"/><circle cx="125" cy="105" r="10"/><path d="M75 138h50"/>'
    ),
    "carpeta": '<path d="M20 55a10 10 0 0 1 10-10h45l20 22h75a10 10 0 0 1 10 10v70a10 10 0 0 1-10 10H30a10 10 0 0 1-10-10z"/>',
    "documento": '<path d="M55 20h65l35 35v120H55z"/><path d="M120 20v35h35M75 95h60M75 125h60M75 155h40"/>',
    "lupa": '<circle cx="85" cy="85" r="55"/><path d="M125 125l55 55"/>',
    "rayo": '<path d="M115 15L45 115h50l-10 70 70-105h-50z"/>',
    "check": '<circle cx="100" cy="100" r="75"/><path d="M65 102l26 26 46-52"/>',
}

NOMBRES = tuple(PICTOGRAMAS)


def svg(nombre: str, tamano: int, color: str) -> str:
    """El pictograma como SVG en línea, del tamaño y color pedidos."""
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{tamano}" height="{tamano}" viewBox="0 0 200 200" '
        f'fill="none" stroke="{color}" stroke-width="7" stroke-linecap="round" stroke-linejoin="round">'
        f"{PICTOGRAMAS[nombre]}</svg>"
    )
