"""Lector del blog público: todo con respuestas simuladas, sin red."""

import httpx
import pytest

from fabrica.fuentes import blog
from fabrica.fuentes.blog import ErrorBlog

WEB = "https://sitio.test"
PARRAFO = "Este es un párrafo con bastante contenido para superar el mínimo de texto. " * 4


def pagina(titulo: str, cuerpo: str, envoltorio: str = "article") -> str:
    return (
        f"<html><head><title>{titulo} | Sitio</title></head><body>"
        "<header>Menú de cabecera</header><nav>Inicio Blog</nav>"
        f"<{envoltorio}><h1>{titulo}</h1><p>{cuerpo}</p>"
        "<script>var x = 1;</script></" + envoltorio + ">"
        "<footer>Pie de página</footer></body></html>"
    )


def sitemap(*urls: tuple[str, str]) -> str:
    filas = "".join(f"<url><loc>{u}</loc><lastmod>{f}</lastmod></url>" for u, f in urls)
    return f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{filas}</urlset>'


def cliente(rutas: dict[str, str]) -> httpx.Client:
    pedidas: list[str] = []

    def manejar(req: httpx.Request) -> httpx.Response:
        pedidas.append(str(req.url))
        if str(req.url) in rutas:
            return httpx.Response(200, text=rutas[str(req.url)])
        return httpx.Response(404)

    c = httpx.Client(transport=httpx.MockTransport(manejar))
    c.pedidas = pedidas  # type: ignore[attr-defined]  # solo para comprobar en tests
    return c


ARTICULOS = {
    f"{WEB}/blog/viejo": pagina("Viejo", PARRAFO),
    f"{WEB}/blog/nuevo": pagina("Nuevo", PARRAFO),
}
SITEMAP_SIMPLE = sitemap(
    (f"{WEB}/", "2026-11-26"),
    (f"{WEB}/blog/viejo", "2026-01-10"),
    (f"{WEB}/blog/nuevo", "2026-11-20"),
    ("https://otro.test/blog/ajeno", "2026-11-27"),
)


def test_sitemap_simple_ordena_del_mas_reciente_y_descarta_portada_y_otros_dominios():
    c = cliente({f"{WEB}/sitemap.xml": SITEMAP_SIMPLE})
    assert [e.url for e in blog.descubrir(WEB, c)] == [f"{WEB}/blog/nuevo", f"{WEB}/blog/viejo"]


def test_sitemap_indice_usa_el_subsitemap_del_blog():
    indice = (
        '<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
        f"<sitemap><loc>{WEB}/paginas.xml</loc></sitemap>"
        f"<sitemap><loc>{WEB}/blog-sitemap.xml</loc></sitemap></sitemapindex>"
    )
    c = cliente(
        {
            f"{WEB}/sitemap.xml": indice,
            f"{WEB}/paginas.xml": sitemap((f"{WEB}/precios", "2026-11-25")),
            f"{WEB}/blog-sitemap.xml": sitemap((f"{WEB}/blog/nuevo", "2026-11-20")),
        }
    )
    assert [e.url for e in blog.descubrir(WEB, c)] == [f"{WEB}/blog/nuevo"]


def test_sitemap_indice_sin_subsitemap_del_blog_filtra_por_la_ruta_blog():
    indice = (
        '<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
        f"<sitemap><loc>{WEB}/a.xml</loc></sitemap></sitemapindex>"
    )
    c = cliente(
        {
            f"{WEB}/sitemap.xml": indice,
            f"{WEB}/a.xml": sitemap(
                (f"{WEB}/precios", "2026-11-25"), (f"{WEB}/blog/nuevo", "2026-11-20")
            ),
        }
    )
    assert [e.url for e in blog.descubrir(WEB, c)] == [f"{WEB}/blog/nuevo"]


RSS = (
    "<rss><channel>"
    f"<item><link>{WEB}/blog/viejo</link><pubDate>Mon, 05 Jan 2026 10:00:00 GMT</pubDate></item>"
    f"<item><link>{WEB}/blog/nuevo</link><pubDate>Fri, 20 Nov 2026 10:00:00 GMT</pubDate></item>"
    "</channel></rss>"
)
ATOM = (
    '<feed xmlns="http://www.w3.org/2005/Atom">'
    f'<entry><link href="{WEB}/blog/viejo"/><updated>2026-01-05T10:00:00Z</updated></entry>'
    f'<entry><link href="{WEB}/blog/nuevo"/><updated>2026-11-20T10:00:00Z</updated></entry>'
    "</feed>"
)


@pytest.mark.parametrize("feed", [RSS, ATOM], ids=["rss", "atom"])
def test_sin_sitemap_se_descubre_por_el_feed_de_la_ruta_habitual(feed):
    c = cliente({f"{WEB}/rss.xml": feed})
    assert [e.url for e in blog.descubrir(WEB, c)] == [f"{WEB}/blog/nuevo", f"{WEB}/blog/viejo"]


def test_el_feed_se_encuentra_por_el_link_alternate_de_la_portada():
    portada = '<html><head><link rel="alternate" type="application/atom+xml" href="/atom.xml"></head></html>'
    c = cliente({f"{WEB}/": portada, f"{WEB}/atom.xml": ATOM})
    assert len(blog.descubrir(WEB, c)) == 2


def test_sin_sitemap_ni_feed_el_error_es_claro():
    with pytest.raises(ErrorBlog, match="No se encontraron artículos"):
        blog.descubrir(WEB, cliente({}))


def test_extraer_prefiere_article_y_quita_menus_scripts_y_pies():
    titulo, texto = blog.extraer(pagina("Mi título", "Cuerpo del artículo"))
    assert titulo == "Mi título"
    assert "Cuerpo del artículo" in texto
    for ruido in ("Menú de cabecera", "Inicio Blog", "var x", "Pie de página"):
        assert ruido not in texto


def test_extraer_usa_main_y_luego_body_sin_cabecera_ni_pie():
    _, con_main = blog.extraer(pagina("T", "Texto en main", "main"))
    assert "Texto en main" in con_main and "Pie de página" not in con_main
    html = "<body><header>Cab</header><div><p>Texto suelto</p></div><footer>Pie</footer></body>"
    _, sin_envoltorio = blog.extraer(html)
    assert "Texto suelto" in sin_envoltorio and "Cab" not in sin_envoltorio


def test_elige_el_mas_reciente_no_usado():
    c = cliente({f"{WEB}/sitemap.xml": SITEMAP_SIMPLE, **ARTICULOS})
    assert blog.elegir(WEB, set(), c).url == f"{WEB}/blog/nuevo"
    assert blog.elegir(WEB, {f"{WEB}/blog/nuevo/"}, c).url == f"{WEB}/blog/viejo"


def test_si_todos_estan_usados_lo_dice():
    c = cliente({f"{WEB}/sitemap.xml": SITEMAP_SIMPLE, **ARTICULOS})
    with pytest.raises(ErrorBlog, match="ya se han usado"):
        blog.elegir(WEB, {f"{WEB}/blog/nuevo", f"{WEB}/blog/viejo"}, c)


def test_una_url_forzada_se_usa_aunque_ya_este_usada_y_sin_leer_el_sitemap():
    c = cliente(ARTICULOS)
    art = blog.elegir(WEB, {f"{WEB}/blog/viejo"}, c, forzada=f"{WEB}/blog/viejo")
    assert art.url == f"{WEB}/blog/viejo" and art.titulo == "Viejo"
    assert f"{WEB}/sitemap.xml" not in c.pedidas  # type: ignore[attr-defined]


def test_sin_web_para_con_un_aviso_claro_y_sin_pedir_nada():
    c = cliente({})
    with pytest.raises(ErrorBlog, match="`web`"):
        blog.elegir("  ", set(), c)
    assert c.pedidas == []  # type: ignore[attr-defined]


def test_no_descarga_de_otro_dominio_ni_siquiera_forzado():
    c = cliente({"https://otro.test/x": pagina("X", PARRAFO)})
    with pytest.raises(ErrorBlog):
        blog.elegir(WEB, set(), c, forzada="https://otro.test/x")
    assert c.pedidas == []  # type: ignore[attr-defined]


def test_salta_un_articulo_ilegible_y_respeta_el_limite_de_paginas():
    rutas = {
        f"{WEB}/sitemap.xml": SITEMAP_SIMPLE,
        f"{WEB}/blog/nuevo": pagina("Corto", "poco"),
        f"{WEB}/blog/viejo": pagina("Viejo", PARRAFO),
    }
    assert blog.elegir(WEB, set(), cliente(rutas)).url == f"{WEB}/blog/viejo"
    c = cliente(rutas)
    with pytest.raises(ErrorBlog, match="No se pudo leer"):
        blog.elegir(WEB, set(), c, max_paginas=1)
    assert f"{WEB}/blog/viejo" not in c.pedidas  # type: ignore[attr-defined]


def test_un_urlset_plano_solo_aporta_las_paginas_del_blog():
    plano = sitemap(
        (f"{WEB}/contacto", "2026-11-27"),
        (f"{WEB}/politica-de-privacidad", "2026-11-26"),
        (f"{WEB}/blog/nuevo", "2026-11-20"),
    )
    c = cliente({f"{WEB}/sitemap.xml": plano})
    assert [e.url for e in blog.descubrir(WEB, c)] == [f"{WEB}/blog/nuevo"]


def test_un_urlset_sin_nada_de_blog_no_cae_a_todo_el_sitio():
    c = cliente({f"{WEB}/sitemap.xml": sitemap((f"{WEB}/contacto", "2026-11-27"))})
    with pytest.raises(ErrorBlog, match="No se encontraron artículos"):
        blog.descubrir(WEB, c)


def test_blog_en_el_dominio_no_hace_pasar_por_blog_un_subsitemap_de_paginas():
    web = "https://blog.sitio.test"
    indice = (
        '<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
        f"<sitemap><loc>{web}/paginas.xml</loc></sitemap></sitemapindex>"
    )
    c = cliente(
        {
            f"{web}/sitemap.xml": indice,
            f"{web}/paginas.xml": sitemap(
                (f"{web}/precios", "2026-11-25"), (f"{web}/blog/nuevo", "2026-11-20")
            ),
        }
    )
    assert [e.url for e in blog.descubrir(web, c)] == [f"{web}/blog/nuevo"]


def test_normalizar_iguala_www_y_http_con_https():
    a = blog.normalizar("http://www.sitio.test/blog/x/")
    assert a == blog.normalizar("https://sitio.test/blog/x?utm=1#f")
    c = cliente({f"{WEB}/sitemap.xml": SITEMAP_SIMPLE, **ARTICULOS})
    assert blog.elegir(WEB, {"http://www.sitio.test/blog/nuevo"}, c).url == f"{WEB}/blog/viejo"


def cliente_con_redirecciones(saltos: dict[str, str], rutas: dict[str, str]):
    pedidas: list[str] = []

    def manejar(req: httpx.Request) -> httpx.Response:
        pedidas.append(str(req.url))
        if str(req.url) in saltos:
            return httpx.Response(302, headers={"location": saltos[str(req.url)]})
        if str(req.url) in rutas:
            return httpx.Response(200, text=rutas[str(req.url)])
        return httpx.Response(404)

    c = httpx.Client(transport=httpx.MockTransport(manejar))
    return c, pedidas


def test_una_redireccion_a_otro_host_no_llega_a_pedirse():
    c, pedidas = cliente_con_redirecciones(
        {f"{WEB}/blog/x": "http://169.254.169.254/latest"},
        {"http://169.254.169.254/latest": "secreto"},
    )
    with pytest.raises(ErrorBlog, match="no es de la web"):
        blog.elegir(WEB, set(), c, forzada=f"{WEB}/blog/x")
    assert pedidas == [f"{WEB}/blog/x"]


def test_una_redireccion_a_otro_puerto_o_a_ida_y_vuelta_por_otro_host_se_corta():
    c, pedidas = cliente_con_redirecciones(
        {f"{WEB}/blog/a": f"{WEB}:6379/blog/a", f"{WEB}/blog/b": "https://interno.test/x"},
        {},
    )
    for url in (f"{WEB}/blog/a", f"{WEB}/blog/b"):
        with pytest.raises(ErrorBlog):
            blog.elegir(WEB, set(), c, forzada=url)
    assert "https://interno.test/x" not in pedidas and f"{WEB}:6379/blog/a" not in pedidas


def test_una_redireccion_dentro_de_la_web_se_sigue_y_hay_tope_de_saltos():
    c, _ = cliente_con_redirecciones(
        {f"{WEB}/blog/viejo-url": f"{WEB}/blog/viejo"},
        {f"{WEB}/blog/viejo": pagina("Viejo", PARRAFO)},
    )
    assert blog.elegir(WEB, set(), c, forzada=f"{WEB}/blog/viejo-url").titulo == "Viejo"
    bucle, _ = cliente_con_redirecciones({f"{WEB}/blog/b": f"{WEB}/blog/b"}, {})
    with pytest.raises(ErrorBlog, match="redirige más de"):
        blog.elegir(WEB, set(), bucle, forzada=f"{WEB}/blog/b")


def test_un_xml_en_iso_8859_1_conserva_los_acentos():
    xml = (
        '<?xml version="1.0" encoding="ISO-8859-1"?>'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
        f"<url><loc>{WEB}/blog/año</loc><lastmod>2026-11-20</lastmod></url></urlset>"
    ).encode("iso-8859-1")
    c = httpx.Client(
        transport=httpx.MockTransport(
            lambda req: (
                httpx.Response(200, content=xml)
                if req.url.path == "/sitemap.xml"
                else httpx.Response(404)
            )
        )
    )
    assert [e.url for e in blog.descubrir(WEB, c)] == [f"{WEB}/blog/año"]


def test_una_descarga_que_tarda_demasiado_se_corta(monkeypatch):
    c = cliente({f"{WEB}/sitemap.xml": SITEMAP_SIMPLE})
    reloj = iter([0.0])
    monkeypatch.setattr(blog.time, "monotonic", lambda: next(reloj, 999.0))
    with pytest.raises(ErrorBlog, match="tarda más de"):
        blog._descargar(c, f"{WEB}/sitemap.xml", WEB)
