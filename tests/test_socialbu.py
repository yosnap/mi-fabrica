import json
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest

from fabrica.estaciones.textos_redes import TextosRedes, redactar_textos, revisar
from fabrica.publicacion.carrusel import ids_de_respuesta, proxima_publicacion, publicar_carrusel
from fabrica.publicacion.socialbu import ErrorSocialBu, SocialBu

CUENTAS = [
    {"id": 1, "type": "instagram.api", "name": "codeia_academy", "active": True},
    {"id": 2, "type": "facebook.page", "name": "Codeia", "active": True},
    {"id": 3, "type": "linkedin.org", "name": "Codeia", "active": True},
    {"id": 4, "type": "linkedin.profile", "name": "Paulo Guachizaca Salcedo", "active": True},
    {"id": 5, "type": "twitter.profile", "name": "CodeIA", "active": True},
    {"id": 6, "type": "twitter.profile", "name": "inactiva", "active": False},
]


class ApiFalsa:
    """Imita SocialBu: cuentas, subida en tres pasos y creación de posts. Guarda lo recibido."""

    def __init__(self, falla_en: str | None = None) -> None:
        self.posts: list[dict] = []
        self.subidos: list[str] = []
        self.auth_a_firmada: list[str | None] = []
        self.cabeceras_firmada: list[dict] = []
        self.falla_en = falla_en
        self._n = 0

    def __call__(self, req: httpx.Request) -> httpx.Response:
        ruta = req.url.path
        if req.url.host == "almacen.test":  # URL firmada: no debe llevar autorización
            self.auth_a_firmada.append(req.headers.get("authorization"))
            self.cabeceras_firmada.append(
                {k: req.headers.get(k) for k in ("content-type", "x-amz-acl", "content-length")}
            )
            falta = req.headers.get("x-amz-acl") != "private"  # sin ella, el almacén responde 403
            return httpx.Response(403 if falta else 200)
        if ruta.endswith("/accounts"):
            return httpx.Response(200, json=CUENTAS)
        if ruta.endswith("/upload_media/status"):
            return httpx.Response(
                200, json={"success": True, "upload_token": "tok-" + req.url.params["key"]}
            )
        if ruta.endswith("/upload_media"):
            nombre = json.loads(req.content)["name"]
            self.subidos.append(nombre)
            return httpx.Response(
                200, json={"signed_url": "https://almacen.test/" + nombre, "key": nombre}
            )
        if ruta.endswith("/posts"):
            cuerpo = json.loads(req.content)
            if self.falla_en and self.falla_en in cuerpo.get("content", ""):
                return httpx.Response(422, json={"message": "Texto demasiado largo"})
            self._n += 1
            self.posts.append(cuerpo)
            return httpx.Response(200, json={"success": True, "posts": [{"id": 100 + self._n}]})
        return httpx.Response(404, json={"message": "no existe"})


def _sb(api: ApiFalsa) -> SocialBu:
    return SocialBu("TOKEN-SECRETO", httpx.MockTransport(api))


def _pngs(tmp_path: Path, n: int = 6) -> list[Path]:
    rutas = []
    for i in range(n):
        r = tmp_path / f"slide-{i + 1:02d}.png"
        from PIL import Image

        Image.new("RGB", (40, 50), (i * 30, 0, 0)).save(r)
        rutas.append(r)
    return rutas


def test_resolver_cuentas_por_tipo_y_nombre_e_ignora_las_inactivas():
    sb = _sb(ApiFalsa())
    assert sb.resolver_cuentas(
        [("instagram.api", "codeia_academy"), ("twitter.profile", "CodeIA")]
    ) == {
        ("instagram.api", "codeia_academy"): 1,
        ("twitter.profile", "CodeIA"): 5,
    }
    with pytest.raises(ErrorSocialBu, match="no conectadas o inactivas"):
        sb.resolver_cuentas([("twitter.profile", "inactiva")])


def test_subir_sigue_los_tres_pasos_y_la_url_firmada_no_lleva_el_token(tmp_path):
    api = ApiFalsa()
    token = _sb(api).subir(_pngs(tmp_path, 1)[0])
    assert token == "tok-slide-01.png" and api.subidos == ["slide-01.png"]
    assert api.auth_a_firmada == [None]
    cab = api.cabeceras_firmada[0]
    assert (
        cab["content-type"] == "image/png"
        and cab["x-amz-acl"] == "private"
        and int(cab["content-length"]) > 0
    )


def test_crear_post_envia_borrador_fecha_utc_adjuntos_y_opciones():
    api = ApiFalsa()
    _sb(api).crear_post(
        [1],
        "Hola",
        datetime(2026, 11, 5, 8, 0, tzinfo=UTC),
        ["t1"],
        {"media_alt_text": ["a"]},
        borrador=True,
    )
    assert api.posts == [
        {
            "accounts": [1],
            "content": "Hola",
            "publish_at": "2026-11-05 08:00:00",
            "draft": True,
            "existing_attachments": [{"upload_token": "t1"}],
            "options": {"media_alt_text": ["a"]},
        }
    ]


def test_los_errores_no_incluyen_el_token():
    sb = SocialBu(
        "TOKEN-SECRETO", httpx.MockTransport(lambda r: httpx.Response(401, json={"message": "no"}))
    )
    with pytest.raises(ErrorSocialBu) as e:
        sb.cuentas()
    assert "TOKEN-SECRETO" not in str(e.value) and "401" in str(e.value)
    with pytest.raises(ErrorSocialBu, match="Falta SOCIALBU_API_KEY"):
        SocialBu("")


def test_proxima_publicacion_es_hoy_si_queda_margen_y_si_no_manana():
    # Madrid en noviembre es UTC+1: las 09:00 locales son las 08:00 UTC.
    temprano = datetime(2026, 11, 4, 6, 0, tzinfo=UTC)  # 07:00 en Madrid
    tarde = datetime(2026, 11, 4, 10, 0, tzinfo=UTC)  # 11:00 en Madrid
    cerca = datetime(2026, 11, 4, 7, 45, tzinfo=UTC)  # 08:45 en Madrid, a 15 min: sin margen
    assert proxima_publicacion(temprano, "09:00", "Europe/Madrid") == datetime(
        2026, 11, 4, 8, 0, tzinfo=UTC
    )
    assert proxima_publicacion(tarde, "09:00", "Europe/Madrid") == datetime(
        2026, 11, 5, 8, 0, tzinfo=UTC
    )
    assert proxima_publicacion(cerca, "09:00", "Europe/Madrid") == datetime(
        2026, 11, 5, 8, 0, tzinfo=UTC
    )


def test_ids_de_respuesta_en_los_formatos_posibles():
    assert ids_de_respuesta({"posts": [{"id": 1}, {"id": 2}]}) == [1, 2]
    assert ids_de_respuesta({"id": 7}) == [7]
    assert ids_de_respuesta([{"id": 3}]) == [3]
    assert ids_de_respuesta({"otra": "cosa"}) == []


# Cuentas de la API falsa de arriba, una o dos por red.
DESTINOS_CARRUSEL = {
    "instagram": [("instagram.api", "codeia_academy")],
    "facebook": [("facebook.page", "Codeia")],
    "linkedin": [("linkedin.org", "Codeia"), ("linkedin.profile", "Paulo Guachizaca Salcedo")],
    "x": [("twitter.profile", "CodeIA")],
}

TEXTOS = {
    "instagram": "ig #a",
    "facebook": "fb codeia.dev",
    "linkedin": "in codeia.dev",
    "x": "tuit",
}


def _publicar(api: ApiFalsa, tmp_path: Path, textos=None, registrar=None) -> list[dict]:
    return publicar_carrusel(
        _sb(api),
        textos or TEXTOS,
        _pngs(tmp_path),
        [f"alt {i}" for i in range(6)],
        "Mi guía",
        datetime(2026, 11, 5, 8, 0, tzinfo=UTC),
        True,
        tmp_path / "pub",
        DESTINOS_CARRUSEL,
        registrar=registrar,
    )


def test_publicar_adapta_cada_red(tmp_path):
    api = ApiFalsa()
    res = _publicar(api, tmp_path)
    assert [r["red"] for r in res] == ["instagram", "facebook", "linkedin", "x"] and all(
        r["ok"] for r in res
    )
    ig, _fb, linkedin, x = api.posts
    assert ig["accounts"] == [1] and len(ig["existing_attachments"]) == 6
    assert ig["options"]["media_alt_text"] == [f"alt {i}" for i in range(6)]
    assert linkedin["accounts"] == [3, 4]  # página y perfil en un solo post
    assert len(linkedin["existing_attachments"]) == 1 and linkedin["options"] == {
        "document_title": "Mi guía"
    }
    assert len(x["existing_attachments"]) == 4 and len(x["options"]["media_alt_text"]) == 4
    assert all(p["draft"] is True for p in api.posts)
    assert "carrusel.pdf" in api.subidos


def test_un_fallo_en_una_red_no_impide_las_demas_y_se_registra_al_momento(tmp_path):
    api = ApiFalsa(falla_en="fb codeia.dev")
    registrados: list[dict] = []
    res = _publicar(api, tmp_path, registrar=registrados.append)
    assert [(r["red"], r["ok"]) for r in res] == [
        ("instagram", True),
        ("facebook", False),
        ("linkedin", True),
        ("x", True),
    ]
    assert "422" in res[1]["error"] and len(registrados) == 4


def test_no_repite_las_redes_que_ya_salieron(tmp_path):
    api = ApiFalsa()
    res = _publicar(api, tmp_path, textos={"x": "tuit"})  # solo queda X pendiente
    assert [r["red"] for r in res] == ["x"] and len(api.posts) == 1


def _t(**kw) -> TextosRedes:
    base = {
        "instagram": "ig #uno #dos",
        "facebook": "fb codeia.dev",
        "linkedin": "in codeia.dev",
        "x": "tuit corto",
    }
    return TextosRedes(**{**base, **kw})


def test_revisar_textos_por_red():
    assert revisar(_t()) == []
    malos = revisar(_t(x="x" * 300, instagram="#a " * 12, facebook="sin web", linkedin=""))
    assert (
        len(malos) == 5
    )  # x largo, demasiados hashtags, facebook sin web, linkedin vacío y sin web


def test_redactar_textos_reintenta_una_vez():
    class LLM:
        def __init__(self):
            self.respuestas, self.prompts = [_t(x="x" * 300), _t()], []

        def estructurado(self, prompt, esquema, modelo, max_tokens=2048):
            self.prompts.append(prompt)
            return self.respuestas.pop(0)

    llm = LLM()
    assert redactar_textos(llm, "m", "tema", "pie", ["d1"]).x == "tuit corto"
    assert len(llm.prompts) == 2 and "máximo 270" in llm.prompts[1]


def test_redactar_textos_recorta_lo_que_pasa_del_limite_tras_el_reintento():
    class LLM:
        def estructurado(self, prompt, esquema, modelo, max_tokens=2048):
            return _t(x="palabra " * 60)

    t = redactar_textos(LLM(), "m", "tema", "pie", ["d1"])
    assert len(t.x) <= 270 and t.x.endswith("…")


def test_redactar_textos_falla_si_tras_el_reintento_falta_lo_que_no_se_puede_recortar():
    from fabrica.calidad.exigencia import ErrorCalidad

    class LLM:
        def estructurado(self, prompt, esquema, modelo, max_tokens=2048):
            return _t(facebook="sin enlace")

    with pytest.raises(ErrorCalidad, match="facebook"):
        redactar_textos(LLM(), "m", "tema", "pie", ["d1"])
