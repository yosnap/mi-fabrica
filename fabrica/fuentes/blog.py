"""Blog público del perfil: descubre sus artículos y extrae el texto limpio de cada uno.

Solo web pública, sin sesión. Los artículos se descubren por el sitemap (que puede ser un índice con
un sub-sitemap del blog) o, si falla, por RSS/Atom. Solo se leen páginas del mismo dominio que la web
del perfil, con tiempo de espera, tamaño máximo por respuesta y límite de páginas por corrida.
"""

import logging
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from urllib.parse import urljoin, urlparse

import httpx

log = logging.getLogger("fabrica.fuentes.blog")

TIEMPO_ESPERA_S = 15.0
MAX_BYTES = 3_000_000
MAX_SITEMAPS = 6
MAX_PAGINAS = 5  # artículos que se intentan leer por corrida
MAX_CARACTERES = 30_000  # del texto de un artículo que pasa a los prompts
MIN_CARACTERES = 200  # menos que esto no es un artículo: es una página vacía o un listado
RUTAS_RSS = ("/rss.xml", "/feed", "/feed.xml")
AGENTE = "fabrica-lector-blog/1.0"


class ErrorBlog(ValueError):
    """No se pudo descubrir o leer el blog; el mensaje dice qué hacer."""


@dataclass(frozen=True)
class Entrada:
    url: str
    fecha: datetime | None


@dataclass(frozen=True)
class Articulo:
    url: str
    titulo: str
    texto: str
    fecha: datetime | None = None


def crear_cliente() -> httpx.Client:
    return httpx.Client(
        timeout=TIEMPO_ESPERA_S,
        follow_redirects=True,
        max_redirects=3,
        headers={"User-Agent": AGENTE, "Accept-Language": "es,en;q=0.5"},
    )


def _host(url: str) -> str:
    host = (urlparse(url).hostname or "").lower()
    return host.removeprefix("www.")


def normalizar(url: str) -> str:
    """Forma comparable de una URL: sin fragmento, sin consulta y sin barra final."""
    p = urlparse(url.strip())
    return f"{p.scheme.lower()}://{(p.hostname or '').lower()}{p.path.rstrip('/')}"


def _descargar(cliente: httpx.Client, url: str, web: str) -> str:
    """Texto de una página pública del dominio de `web`. Lanza ErrorBlog si no se puede leer."""
    if _host(url) != _host(web):
        raise ErrorBlog(f"{url} no es del dominio {_host(web)}")
    try:
        with cliente.stream("GET", url) as r:
            if _host(str(r.url)) != _host(web):
                raise ErrorBlog(f"{url} redirige fuera del dominio {_host(web)}")
            if r.status_code != 200:
                raise ErrorBlog(f"{url} respondió {r.status_code}")
            trozos: list[bytes] = []
            total = 0
            for trozo in r.iter_bytes():
                total += len(trozo)
                if total > MAX_BYTES:
                    raise ErrorBlog(f"{url} pesa más de {MAX_BYTES // 1_000_000} MB")
                trozos.append(trozo)
            return b"".join(trozos).decode(r.encoding or "utf-8", errors="replace")
    except httpx.HTTPError as e:
        raise ErrorBlog(f"No se pudo leer {url}: {type(e).__name__}") from e


# --- Fechas y XML -----------------------------------------------------------------------------


def _fecha(texto: str | None) -> datetime | None:
    if not texto or not texto.strip():
        return None
    bruto = texto.strip()
    try:
        f = datetime.fromisoformat(bruto)
    except ValueError:
        try:
            f = parsedate_to_datetime(bruto)
        except (TypeError, ValueError):
            return None
    return f if f.tzinfo else f.replace(tzinfo=UTC)


def _raiz(xml: str, url: str) -> ET.Element:
    try:
        raiz = ET.fromstring(xml.lstrip("﻿").encode("utf-8"))
    except ET.ParseError as e:
        raise ErrorBlog(f"{url} no es un XML válido") from e
    for el in raiz.iter():  # sin espacios de nombres: «{ns}url» pasa a «url»
        el.tag = el.tag.rsplit("}", 1)[-1] if isinstance(el.tag, str) else el.tag
    return raiz


def _hijo(el: ET.Element, nombre: str) -> str | None:
    h = el.find(nombre)
    return h.text.strip() if h is not None and h.text and h.text.strip() else None


def _entradas_sitemap(raiz: ET.Element) -> list[Entrada]:
    return [
        Entrada(loc, _fecha(_hijo(u, "lastmod")))
        for u in raiz.findall("url")
        if (loc := _hijo(u, "loc"))
    ]


def _entradas_rss(raiz: ET.Element, base: str) -> list[Entrada]:
    entradas = []
    for item in raiz.iter("item"):
        if enlace := _hijo(item, "link"):
            entradas.append(Entrada(urljoin(base, enlace), _fecha(_hijo(item, "pubDate"))))
    for entry in raiz.iter("entry"):
        enlaces = [
            e.get("href", "")
            for e in entry.findall("link")
            if e.get("rel", "alternate") == "alternate"
        ]
        if enlaces and enlaces[0]:
            fecha = _hijo(entry, "published") or _hijo(entry, "updated")
            entradas.append(Entrada(urljoin(base, enlaces[0]), _fecha(fecha)))
    return entradas


def _por_fecha(entradas: list[Entrada]) -> list[Entrada]:
    """Sin repetidas, de la más reciente a la más antigua; las que no traen fecha, al final."""
    vistas: dict[str, Entrada] = {}
    for e in entradas:
        vistas.setdefault(normalizar(e.url), e)
    return sorted(
        vistas.values(), key=lambda e: e.fecha or datetime.min.replace(tzinfo=UTC), reverse=True
    )


def _por_sitemap(cliente: httpx.Client, web: str) -> list[Entrada]:
    url = f"{web}/sitemap.xml"
    raiz = _raiz(_descargar(cliente, url, web), url)
    if raiz.tag != "sitemapindex":
        return _entradas_sitemap(raiz)
    subs = [loc for s in raiz.findall("sitemap") if (loc := _hijo(s, "loc"))]
    del_blog = [s for s in subs if "blog" in s.lower()]
    elegidos = del_blog or subs[:MAX_SITEMAPS]
    entradas: list[Entrada] = []
    for sub in elegidos[:MAX_SITEMAPS]:
        try:
            entradas += _entradas_sitemap(_raiz(_descargar(cliente, sub, web), sub))
        except ErrorBlog as e:
            log.warning("Se salta el sitemap %s: %s", sub, e)
    if not del_blog:  # sin sitemap del blog, solo valen las URLs que cuelgan de /blog
        entradas = [e for e in entradas if "/blog" in urlparse(e.url).path] or entradas
    return entradas


class _Enlaces(HTMLParser):
    """Feeds anunciados en la cabecera: <link rel="alternate" type="application/rss+xml">."""

    def __init__(self) -> None:
        super().__init__()
        self.feeds: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = dict(attrs)
        anuncia_feed = re.search(r"(rss|atom)\+xml", a.get("type") or "", re.IGNORECASE)
        es_alternativa = "alternate" in (a.get("rel") or "").lower()
        if tag == "link" and es_alternativa and anuncia_feed and a.get("href"):
            self.feeds.append(a["href"] or "")


def _por_feed(cliente: httpx.Client, web: str) -> list[Entrada]:
    candidatos: list[str] = []
    try:
        portada = _Enlaces()
        portada.feed(_descargar(cliente, web + "/", web))
        candidatos += [urljoin(web + "/", f) for f in portada.feeds]
    except ErrorBlog as e:
        log.info("La portada de %s no se pudo leer para buscar el feed: %s", web, e)
    candidatos += [web + r for r in RUTAS_RSS]
    for url in dict.fromkeys(candidatos):
        try:
            entradas = _entradas_rss(_raiz(_descargar(cliente, url, web), url), url)
        except ErrorBlog:
            continue
        if entradas:
            return entradas
    return []


def descubrir(web: str, cliente: httpx.Client) -> list[Entrada]:
    """Artículos del blog de `web`, del más reciente al más antiguo. Lanza ErrorBlog si no hay ninguno."""
    web = web.rstrip("/")
    try:
        entradas = _por_sitemap(cliente, web)
    except ErrorBlog as e:
        log.info("Sitemap no disponible (%s); se prueba el RSS", e)
        entradas = []
    if not entradas:
        entradas = _por_feed(cliente, web)
    entradas = [
        e for e in entradas if _host(e.url) == _host(web) and urlparse(e.url).path.strip("/")
    ]
    if not entradas:
        raise ErrorBlog(f"No se encontraron artículos en {web} (ni en su sitemap ni en su RSS)")
    return _por_fecha(entradas)


# --- Texto del artículo -----------------------------------------------------------------------

_OMITIR = {"script", "style", "noscript", "svg", "template", "nav", "aside", "form", "button"}
_OMITIR_EN_PAGINA = {"header", "footer"}  # solo fuera de <article>/<main>
_BLOQUES = {"p", "div", "section", "li", "ul", "ol", "tr", "br", "pre", "blockquote", "table"}
_TITULOS = {"h1", "h2", "h3", "h4", "h5", "h6"}


class _Texto(HTMLParser):
    """Recoge a la vez el texto del <article>, el del <main> y el del cuerpo sin cabecera ni pie."""

    def __init__(self) -> None:
        super().__init__()
        self.partes: dict[str, list[str]] = {"article": [], "main": [], "body": []}
        self._dentro = {"article": 0, "main": 0}
        self._omitir = 0
        self._omitir_pagina = 0
        self._en_h1 = False
        self._en_title = False
        self.h1: list[str] = []
        self.title: list[str] = []
        self.og_title = ""

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "meta":
            a = dict(attrs)
            if a.get("property") == "og:title" and a.get("content"):
                self.og_title = a["content"] or ""
        if tag == "title":
            self._en_title = True
        if tag in self._dentro:
            self._dentro[tag] += 1
        if tag in _OMITIR:
            self._omitir += 1
        if tag in _OMITIR_EN_PAGINA:
            self._omitir_pagina += 1
        if tag == "h1" and not self.h1:
            self._en_h1 = True
        if tag in _BLOQUES or tag in _TITULOS:
            self._escribir("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag == "title":
            self._en_title = False
        if tag == "h1":
            self._en_h1 = False
        if tag in self._dentro and self._dentro[tag] > 0:
            self._dentro[tag] -= 1
        if tag in _OMITIR and self._omitir > 0:
            self._omitir -= 1
        if tag in _OMITIR_EN_PAGINA and self._omitir_pagina > 0:
            self._omitir_pagina -= 1
        if tag in _BLOQUES or tag in _TITULOS:
            self._escribir("\n")

    def _escribir(self, texto: str) -> None:
        if self._omitir:
            return
        for contenedor, nivel in self._dentro.items():
            if nivel:
                self.partes[contenedor].append(texto)
        if not self._omitir_pagina:
            self.partes["body"].append(texto)

    def handle_data(self, data: str) -> None:
        if self._en_title:
            self.title.append(data)
        if self._en_h1 and not self._omitir:
            self.h1.append(data)
        self._escribir(data)


def _limpiar(partes: list[str]) -> str:
    lineas = (" ".join(l.split()) for l in "".join(partes).splitlines())
    return "\n".join(l for l in lineas if l)


def _titulo(p: _Texto) -> str:
    """El h1 de la página; si no, og:title o <title> sin el nombre del sitio («Título | Sitio»)."""
    h1 = " ".join(" ".join(p.h1).split())
    if h1:
        return h1
    for candidato in (p.og_title, "".join(p.title)):
        limpio = " ".join(candidato.split())
        if limpio:
            return limpio.split(" | ")[0].strip()
    return ""


def extraer(html: str) -> tuple[str, str]:
    """(título, texto) de una página: el <article>, si no el <main>, si no el cuerpo sin cabecera ni pie."""
    p = _Texto()
    p.feed(html)
    p.close()
    texto = ""
    for contenedor in ("article", "main", "body"):
        texto = _limpiar(p.partes[contenedor])
        if len(texto) >= MIN_CARACTERES:
            break
    return _titulo(p), texto[:MAX_CARACTERES]


def leer(url: str, web: str, cliente: httpx.Client, fecha: datetime | None = None) -> Articulo:
    """Descarga un artículo y devuelve su título y su texto limpio."""
    titulo, texto = extraer(_descargar(cliente, url, web))
    if len(texto) < MIN_CARACTERES:
        raise ErrorBlog(f"{url} no tiene texto de artículo suficiente")
    return Articulo(url, titulo or url, texto, fecha)


def elegir(
    web: str,
    usadas: set[str],
    cliente: httpx.Client,
    forzada: str | None = None,
    max_paginas: int = MAX_PAGINAS,
) -> Articulo:
    """El artículo más reciente que el perfil aún no ha usado, o el que se fuerce por su URL.

    Lanza ErrorBlog si no hay web, no hay artículos o no queda ninguno sin usar."""
    web = web.strip().rstrip("/")
    if not web:
        raise ErrorBlog("El perfil no tiene `web` en perfil.toml: sin su blog no hay ideas")
    if forzada:
        return leer(forzada, web, cliente)
    ya = {normalizar(u) for u in usadas}
    libres = [e for e in descubrir(web, cliente) if normalizar(e.url) not in ya]
    if not libres:
        raise ErrorBlog(
            f"Todos los artículos de {web} ya se han usado; publica uno nuevo o fuerza una URL"
        )
    ultimo: ErrorBlog | None = None
    for e in libres[:max_paginas]:
        try:
            return leer(e.url, web, cliente, e.fecha)
        except ErrorBlog as err:
            log.warning("Se salta el artículo %s: %s", e.url, err)
            ultimo = err
    raise ErrorBlog(
        f"No se pudo leer ninguno de los {min(len(libres), max_paginas)} artículos más recientes: {ultimo}"
    )
