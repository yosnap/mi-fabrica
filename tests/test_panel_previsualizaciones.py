import logging
from pathlib import Path

import pytest

from fabrica.panel import previsualizaciones as pv
from tests.test_panel_corridas import RUN, Falsa, detalle

REDES = ("x", "instagram", "facebook", "linkedin", "youtube", "tiktok")


def archivo(i: int, tipo: str) -> dict:
    return {"id": i, "tipo": tipo, "ruta": f"{RUN}/{tipo}/{i}.png", "bytes": 1}


def publicacion(red="x", formato="carrusel", texto="Hola", estado="borrador") -> dict:
    return {"red": red, "formato": formato, "estado": estado, "texto": texto, "error": None}


def hecha(red="x", formato="carrusel", texto="Hola", archivos=None, avatar=None) -> pv.Maqueta:
    return pv.maqueta(
        publicacion(red, formato, texto),
        archivos if archivos is not None else [],
        RUN,
        "/p/prueba",
        "prueba",
        "Perfil de prueba",
        avatar,
    )


@pytest.mark.parametrize(
    ("red", "plantilla"),
    [
        ("x", "previa-x"),
        ("instagram", "previa-instagram"),
        ("facebook", "previa-facebook"),
        ("linkedin", "previa-linkedin"),
        ("youtube", "previa-video"),
        ("tiktok", "previa-video"),
        ("mastodon", "previa-generica"),
        ("", "previa-generica"),
    ],
)
def test_cada_red_tiene_su_plantilla_y_las_desconocidas_la_generica(red, plantilla):
    assert hecha(red).plantilla == f"parciales/{plantilla}.html"


def test_la_red_desconocida_conserva_su_nombre():
    assert hecha("mastodon").nombre_red == "Mastodon"


def test_instagram_usa_el_carrusel_y_youtube_y_tiktok_el_reel():
    arch = [archivo(1, "carrusel"), archivo(2, "carrusel_reel"), archivo(3, "miniatura_A")]
    assert hecha("instagram", "carrusel", archivos=arch).medio.url.endswith("/archivos/1")
    assert hecha("youtube", "short", archivos=arch).medio.url.endswith("/archivos/2")
    assert hecha("tiktok", "carrusel", archivos=arch).medio.url.endswith("/archivos/2")
    assert hecha("instagram", "reel", archivos=arch).medio.url.endswith("/archivos/2")


def test_sin_el_tipo_preferido_vale_la_primera_imagen_y_nunca_el_video():
    solo_reel = [{"id": 9, "tipo": "reel", "ruta": "a/reel.mp4", "bytes": 1}]
    assert hecha("youtube", archivos=solo_reel).medio is None
    assert hecha("instagram", archivos=[archivo(4, "miniatura_B")]).medio.url.endswith("/4")
    assert hecha("x", archivos=[]).medio is None


def test_el_medio_apunta_a_la_ruta_del_panel_del_perfil():
    m = hecha("x", archivos=[archivo(7, "carrusel")])
    assert m.medio.url == f"/p/prueba/corridas/{RUN}/archivos/7"


def test_recortar_respeta_el_limite_sin_partir_palabras():
    assert pv.recortar("corto", 10) == ("corto", False)
    texto, cortado = pv.recortar("uno dos tres cuatro", 10)
    assert cortado and texto == "uno dos…"
    assert len(pv.recortar("x" * 50, 10)[0]) <= 11


def test_cada_red_recorta_a_su_longitud():
    largo = "palabra " * 80
    cortos = {r: hecha(r, texto=largo) for r in REDES}
    assert all(m.recortado for m in cortos.values())
    total = {r: sum(len(t) for _, t in m.segmentos or m.titulo) for r, m in cortos.items()}
    assert all(total[r] <= pv.LIMITES[r] + 1 for r in REDES)
    assert cortos["x"].caracteres == len(largo)


def test_segmentos_distinguen_menciones_y_etiquetas_sin_tocar_el_resto():
    segs = pv.segmentos("Hola @ana, mira #IA y a@b.es #1")
    assert ("mencion", "@ana") in segs and ("etiqueta", "#IA") in segs
    assert not any(t == "mencion" and "@b" in x for t, x in segs)
    assert "".join(x for _, x in segs) == "Hola @ana, mira #IA y a@b.es #1"


def test_handle_sale_de_los_destinos_del_perfil():
    assert hecha("x").handle == "@cuenta_x"
    assert hecha("facebook").handle == "Pagina"
    assert hecha("mastodon").handle == ""


@pytest.fixture
def f(tmp_path):
    return Falsa(tmp_path / "artefactos")


@pytest.fixture
def ficha_completa(f):
    textos = {r: f"Texto de {r} #IA @alguien\nsegunda línea" for r in REDES}
    pubs = [publicacion(r, "reel", textos[r]) for r in REDES]
    arch = [
        {"id": 1, "tipo": "carrusel", "ruta": f"{RUN}/carrusel/slide-01.png", "bytes": 10},
        {"id": 2, "tipo": "reel", "ruta": f"{RUN}/reel/reel.mp4", "bytes": 10},
    ]
    f.detalles[RUN] = lambda: detalle(publicaciones=pubs, archivos=arch)
    return f


def test_la_ficha_pinta_una_maqueta_por_publicacion_con_su_etiqueta(ficha_completa):
    html = ficha_completa.cliente().get(f"/p/prueba/corridas/{RUN}").text
    assert html.count('class="previa ') == len(REDES)
    for clase in ("previa-x", "previa-instagram", "previa-facebook", "previa-linkedin"):
        assert clase in html
    assert "previa-youtube" in html and "previa-tiktok" in html
    assert "Aproximación" in html and "Cómo se verá" in html
    assert "@cuenta_x" in html and "previa-avatar" in html
    assert 'loading="lazy"' in html and "<video" in html
    # La maqueta usa la imagen, no el vídeo: el único `<video>` es el de la sección de artefactos.
    assert html.count("<video") == 1
    assert f"/p/prueba/corridas/{RUN}/archivos/1" in html


def test_sin_imagen_la_maqueta_deja_un_hueco_con_texto(f):
    f.detalles[RUN] = lambda: detalle(archivos=[])
    html = f.cliente().get(f"/p/prueba/corridas/{RUN}").text
    assert "previa-hueco" in html and "no tiene imagen" in html


def test_el_texto_de_la_publicacion_no_abre_xss_ni_enlaces(f):
    mal = (
        '<script>alert(1)</script> <img src=x onerror=alert(2)> #<b>x</b> "><a href="javascript:1">'
    )
    pubs = [
        publicacion("youtube", "reel", mal),
        publicacion("x", "reel", mal),
        publicacion("instagram", "reel", "@ana #IA " + mal),
    ]
    f.detalles[RUN] = lambda: detalle(publicaciones=pubs)
    html = f.cliente().get(f"/p/prueba/corridas/{RUN}").text
    previas = html[html.index("Cómo se verá") : html.index("<h3>Texto completo</h3>")]
    for peligro in ("<script", "<img src=x", "<b>x", "<a href=", 'javascript:1"'):
        assert peligro not in previas
    assert "&lt;script&gt;" in previas
    assert '<span class="previa-mencion">@ana</span>' in previas
    assert '<span class="previa-etiqueta">#IA</span>' in previas


def test_un_fallo_al_preparar_las_maquetas_no_rompe_la_ficha(f, monkeypatch):
    def roto(*a, **k):
        raise RuntimeError("boom")

    monkeypatch.setattr(pv, "maquetas", roto)
    r = f.cliente().get(f"/p/prueba/corridas/{RUN}")
    assert r.status_code == 200 and "Cómo se verá" not in r.text and "Texto &lt;b&gt;x" in r.text


def test_recortar_corta_en_cualquier_espacio_en_blanco():
    texto, cortado = pv.recortar("hola\nmundo\nlargo\nmuy", 12)
    assert cortado and texto == "hola\nmundo…"
    assert pv.recortar("uno\tdos\ttres", 9)[0] == "uno\tdos…"


def test_recortar_no_parte_un_emoji_unido():
    familia = "\U0001f468\u200d\U0001f469\u200d\U0001f467\u200d\U0001f466"
    for limite in range(1, 30):
        texto, _ = pv.recortar(familia * 30, limite)
        assert "\u200d…" not in texto and texto.count("\u200d") % 3 == 0


def test_recortar_no_acumula_puntos_con_los_suspensivos():
    assert pv.recortar("típicos... y mucho más texto aquí", 10)[0] == "típicos…"
    assert pv.recortar("típicos…. y mucho más texto aquí", 9)[0] == "típicos…"
    assert not pv.recortar("a" * 30 + "....", 31)[0].endswith("....")


def test_las_direcciones_no_se_pintan_como_menciones_ni_etiquetas():
    texto = "Mira https://ejemplo.es/@ana/#parte y www.ejemplo.es/#x con #IA"
    segs = pv.segmentos(texto)
    assert [t for t, _ in segs if t != "texto"] == ["etiqueta"]
    assert "".join(x for _, x in segs) == texto
    assert pv.segmentos("a/#b @c")[0] == ("texto", "a/#b ")


def test_los_enlaces_de_imagen_tienen_nombres_distintos_por_red():
    arch = [archivo(1, "carrusel")]
    nombres = {hecha(r, "reel", archivos=arch).medio.alt for r in REDES}
    assert len(nombres) == len(REDES)
    assert (
        hecha("x", "carrusel", archivos=arch).medio.alt
        != hecha("x", "reel", archivos=arch).medio.alt
    )


def test_con_solo_video_el_hueco_lo_dice():
    solo_reel = [{"id": 9, "tipo": "reel", "ruta": "a/reel.mp4", "bytes": 1}]
    assert hecha("x", archivos=solo_reel).solo_video
    assert not hecha("x", archivos=[]).solo_video
    assert not hecha("x", archivos=[archivo(1, "carrusel")]).solo_video


def test_la_ficha_con_solo_video_no_promete_imagen(f):
    f.detalles[RUN] = lambda: detalle(
        archivos=[{"id": 2, "tipo": "reel", "ruta": "a/r.mp4", "bytes": 1}]
    )
    html = f.cliente().get(f"/p/prueba/corridas/{RUN}").text
    assert "solo tiene vídeo" in html and "no tiene imagen" not in html


def test_youtube_avisa_de_que_el_texto_sigue():
    corto = hecha("youtube", texto="Título corto\nresto del texto")
    assert corto.recortado and corto.titulo[-1][1].endswith("Título corto…")
    entero = hecha("youtube", texto="Título corto")
    assert not entero.recortado and entero.titulo[-1][1] == "Título corto"
    largo = hecha("youtube", texto="palabra " * 40)
    assert largo.titulo[-1][1].endswith("…") and not largo.titulo[-1][1].endswith("……")


def test_la_cuenta_sale_solo_del_formato_de_la_publicacion():
    # En el perfil de prueba YouTube solo tiene cuenta en reel y short, no en carrusel.
    assert hecha("youtube", "reel").handle == "Canal"
    assert hecha("youtube", "carrusel").handle == ""
    assert hecha("youtube", "formato-raro").handle == ""
    assert hecha("linkedin", "carrusel").handle == "Empresa"
    assert hecha("linkedin", "reel").handle == ""


def test_sin_cuenta_la_maqueta_enseña_el_nombre_del_perfil(f):
    f.detalles[RUN] = lambda: detalle(publicaciones=[publicacion("youtube", "carrusel", "Hola")])
    html = f.cliente().get(f"/p/prueba/corridas/{RUN}").text
    previa = html[html.index("Cómo se verá") :]
    assert "Canal" not in previa.split("Texto completo")[0] and "Prueba" in previa


def datos_de(pubs):
    return {"id": RUN, "publicaciones": pubs, "archivos": []}


def test_un_fallo_en_una_publicacion_conserva_las_demas_y_se_registra(caplog):
    pubs = [publicacion("x"), {"red": "instagram"}, publicacion("facebook")]
    with caplog.at_level(logging.ERROR, logger="fabrica.panel"):
        hechas = pv.maquetas(datos_de(pubs), "prueba", "/p/prueba", "Prueba", False)
    assert [m.red for m in hechas] == ["x", "facebook"]
    assert any("instagram" in r.getMessage() for r in caplog.records)


def test_los_destinos_se_leen_una_vez_por_formato_y_peticion(monkeypatch):
    llamadas = []
    original = pv.destinos.destinos_de

    def contada(perfil, formato):
        llamadas.append(formato)
        return original(perfil, formato)

    monkeypatch.setattr(pv.destinos, "destinos_de", contada)
    pubs = [publicacion(r, "reel") for r in REDES] + [publicacion("x", "carrusel")]
    pv.maquetas(datos_de(pubs), "prueba", "/p/prueba", "Prueba", False)
    assert sorted(llamadas) == ["carrusel", "reel"]


def test_el_foco_del_enlace_de_imagen_va_hacia_dentro():
    css = Path(pv.__file__).with_name("estaticos").joinpath("panel.css").read_text(encoding="utf-8")
    regla = next(
        linea
        for linea in css.splitlines()
        if linea.startswith(".previa .previa-medio:focus-visible {")
    )
    assert "outline-offset: -" in regla


def test_los_parciales_de_las_maquetas_no_cargan_nada_de_fuera():
    carpeta = Path(pv.__file__).with_name("plantillas") / "parciales"
    ficheros = [carpeta / "_previa.html", *carpeta.glob("previa-*.html")]
    assert len(ficheros) == 7
    for fichero in ficheros:
        contenido = fichero.read_text(encoding="utf-8")
        assert "http://" not in contenido and "https://" not in contenido, fichero.name
        assert "//" not in contenido.replace("{#", "").replace("#}", "").replace("</", ""), (
            fichero.name
        )
