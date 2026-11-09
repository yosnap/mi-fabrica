"""Encuentra cuentas de TikTok, X e Instagram con la búsqueda web: ninguna de las tres deja buscar
cuentas por sus propios medios sin sesión. X sale directamente de los resultados; en TikTok e
Instagram el buscador no devuelve perfiles, así que se leen artículos del tipo «cuentas que seguir» y
se sacan los usuarios que enlazan. Solo se devuelven cuentas que aparecen en páginas reales (el modelo
nunca inventa una); las de TikTok se comprueban además con sus vídeos recientes.
"""

import logging
import re
from collections.abc import Callable
from statistics import mean
from urllib.parse import urlparse

import httpx

from fabrica.busqueda import Buscador
from fabrica.vigilancia.modelos import Candidato, ErrorFuente, Pieza

log = logging.getLogger("fabrica.cuentas_web")

COMPROBAR_POR_CONSULTA = 6
ARTICULOS_POR_CONSULTA = 4
MAX_BYTES_ARTICULO = 1_500_000
VIDEOS_A_COMPROBAR = 5

# Primer segmento de la URL que no es una cuenta.
_RESERVADOS = {
    "x": {
        "i",
        "home",
        "search",
        "explore",
        "hashtag",
        "intent",
        "share",
        "login",
        "settings",
        "messages",
        "notifications",
        "compose",
        "tos",
        "privacy",
        "about",
    },
    "instagram": {
        "p",
        "reel",
        "reels",
        "explore",
        "stories",
        "accounts",
        "tv",
        "direct",
        "about",
        "legal",
        "web",
        "developer",
        "tags",
        "locations",
    },
}
_PATRONES = {
    "tiktok": re.compile(r"^https?://(?:www\.)?tiktok\.com/@([A-Za-z0-9_.]{2,24})(?:[/?#]|$)"),
    "x": re.compile(
        r"^https?://(?:www\.|mobile\.)?(?:x|twitter)\.com/([A-Za-z0-9_]{1,15})(?:[/?#]|$)"
    ),
    "instagram": re.compile(r"^https?://(?:www\.)?instagram\.com/([A-Za-z0-9_.]{1,30})(?:[/?#]|$)"),
}
_ENLACES = {
    "tiktok": re.compile(r"tiktok\.com/@([A-Za-z0-9_.]{2,24})(?![A-Za-z0-9_.])"),
    "instagram": re.compile(r"instagram\.com/([A-Za-z0-9_.]{1,30})(?![A-Za-z0-9_.])"),
    # Sin el lookbehind, «box.com/» o «netflix.com/» se leerían como perfiles de x.com.
    "x": re.compile(r"(?<![A-Za-z0-9.-])(?:x|twitter)\.com/([A-Za-z0-9_]{1,15})(?![A-Za-z0-9_])"),
}
URL_CUENTA = {
    "tiktok": "https://www.tiktok.com/@{}",
    "x": "https://x.com/{}",
    "instagram": "https://www.instagram.com/{}/",
}
_SITIO = {"tiktok": "tiktok.com/@", "x": "x.com", "instagram": "instagram.com"}

Piezas = Callable[[str, int], list[Pieza]]


def usuario_de_url(plataforma: str, url: str) -> str | None:
    """Nombre de la cuenta que aparece en una URL de resultado, o None si no es una cuenta."""
    m = _PATRONES[plataforma].match(url)
    if not m:
        return None
    usuario = m.group(1)
    return None if usuario.lower() in _RESERVADOS.get(plataforma, set()) else usuario


def usuarios_en_texto(plataforma: str, texto: str) -> list[str]:
    """Usuarios de la red cuyos perfiles enlaza el texto, en orden de aparición y sin repetir."""
    vistos: dict[str, str] = {}
    for m in _ENLACES[plataforma].finditer(texto):
        usuario = m.group(1).rstrip(".")  # el punto de cierre de una frase no es del usuario
        if len(usuario) >= 2 and usuario_de_url(plataforma, f"https://{m.group(0)}") is not None:
            vistos.setdefault(usuario.lower(), usuario)
    return list(vistos.values())


def resumen_actividad(piezas: list[Pieza]) -> str:
    vistas = [p.vistas for p in piezas if p.vistas is not None]
    fechas = [p.publicado for p in piezas if p.publicado]
    texto = f"{len(piezas)} vídeos recientes"
    if vistas:
        texto += f", media de {round(mean(vistas)):,} vistas".replace(",", ".")
    if fechas:
        texto += f", el último de {max(fechas):%Y-%m-%d}"
    return texto


class CuentasWeb:
    def __init__(
        self,
        buscador: Buscador,
        piezas_tiktok: Piezas | None = None,
        http: httpx.Client | None = None,
    ) -> None:
        self._buscador = buscador
        self._piezas_tiktok = piezas_tiktok
        self._http = http or httpx.Client(
            timeout=12,
            follow_redirects=True,
            headers={"User-Agent": "mi-fabrica/0.9 (niche research)"},
        )

    def _usuarios_en_pagina(self, plataforma: str, url: str) -> list[str]:
        """Usuarios de la red cuyos perfiles enlaza la página, en orden de aparición y sin repetir."""
        if urlparse(url).scheme != "https":
            return []
        try:
            r = self._http.get(url)
        except httpx.HTTPError:
            return []
        if r.status_code != 200:
            return []
        return usuarios_en_texto(plataforma, r.text[:MAX_BYTES_ARTICULO])

    def _desde_articulos(self, plataforma: str, consulta: str) -> dict[str, Candidato]:
        nombre_red = {"tiktok": "TikTok", "instagram": "Instagram"}[plataforma]
        resultados = self._buscador.buscar(f"cuentas de {nombre_red} que seguir sobre {consulta}")
        cuentas: dict[str, Candidato] = {}
        for r in resultados[:ARTICULOS_POR_CONSULTA]:
            for usuario in self._usuarios_en_pagina(plataforma, r.url):
                cuentas.setdefault(
                    usuario.lower(),
                    Candidato(
                        plataforma=plataforma,
                        identificador=usuario.lower(),
                        nombre=f"@{usuario}",
                        url=URL_CUENTA[plataforma].format(usuario),
                        descripcion=f"Aparece en: {r.titulo}. {r.resumen}"[:300],
                    ),
                )
        return cuentas

    def _encontrar(self, plataforma: str, consulta: str) -> dict[str, Candidato]:
        resultados = self._buscador.buscar(f"site:{_SITIO[plataforma]} {consulta}")
        cuentas: dict[str, Candidato] = {}
        for r in resultados:
            usuario = usuario_de_url(plataforma, r.url)
            if usuario is None:
                continue
            c = cuentas.get(usuario.lower())
            texto = f"{r.titulo}. {r.resumen}".strip()
            if c is None:
                cuentas[usuario.lower()] = Candidato(
                    plataforma=plataforma,
                    identificador=usuario.lower(),
                    nombre=f"@{usuario}",
                    url=URL_CUENTA[plataforma].format(usuario),
                    descripcion=texto[:300],
                )
        return cuentas

    def buscar(self, plataforma: str) -> Callable[[str], list[Candidato]]:
        """Función de búsqueda para `descubrir`: consulta -> cuentas candidatas de esa plataforma."""

        def _buscar(consulta: str) -> list[Candidato]:
            if plataforma == "x":
                cuentas = self._encontrar(plataforma, consulta)
            else:
                cuentas = self._desde_articulos(plataforma, consulta)
            if plataforma != "tiktok" or self._piezas_tiktok is None:
                return list(cuentas.values())
            return self._comprobar_tiktok(list(cuentas.values())[:COMPROBAR_POR_CONSULTA])

        return _buscar

    def _comprobar_tiktok(self, candidatos: list[Candidato]) -> list[Candidato]:
        """Se quedan las cuentas que responden, con su actividad real en la descripción."""
        assert self._piezas_tiktok is not None
        vivas: list[Candidato] = []
        for c in candidatos:
            try:
                piezas = self._piezas_tiktok(c.identificador, VIDEOS_A_COMPROBAR)
            except ErrorFuente as e:
                log.info("Cuenta de TikTok descartada (%s): %s", c.nombre, e)
                continue
            if not piezas:
                continue
            vivas.append(
                Candidato(
                    plataforma=c.plataforma,
                    identificador=c.identificador,
                    nombre=c.nombre,
                    url=c.url,
                    descripcion=f"{c.descripcion[:200]} | {resumen_actividad(piezas)}",
                )
            )
        return vivas
