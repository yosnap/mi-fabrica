"""Linkpost como servicio de publicación: cliente HTTP (transporte falso), destinos y carrusel en borrador."""

import json
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest

from fabrica.perfiles import claves
from fabrica.publicacion import destinos, publicador
from fabrica.publicacion.carrusel import ids_de_respuesta, publicar_carrusel
from fabrica.publicacion.linkpost import ErrorIncierto, ErrorLinkpost, LinkPost

CUENTAS = [
    {
        "id": 11,
        "platform": "instagram",
        "name": "codeia",
        "health": "ok",
        "formats": ["carousel", "reel"],
    },
    {"id": 12, "platform": "linkedin", "name": "Codeia", "formats": [{"format": "document"}]},
    {"id": 13, "platform": "youtube", "name": "Canal", "formats": ["video", "short"]},
]
CUANDO = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)


class ApiFalsa:
    def __init__(self, post_responde: httpx.Response | None = None) -> None:
        self.posts: list[dict] = []
        self.peticiones: list[httpx.Request] = []
        self.auth_a_subida: list[str | None] = []
        self.post_responde = post_responde
        self._n = 0

    def __call__(self, req: httpx.Request) -> httpx.Response:
        self.peticiones.append(req)
        if req.url.host == "almacen.test":
            self.auth_a_subida.append(req.headers.get("authorization"))
            return httpx.Response(200)
        ruta = req.url.path
        if ruta.endswith("/accounts"):
            return httpx.Response(200, json={"data": CUENTAS})
        if ruta.endswith("/uploads"):
            self._n += 1
            return httpx.Response(
                200,
                json={
                    "data": {
                        "id": f"up{self._n}",
                        "upload_url": f"https://almacen.test/f{self._n}",
                        "method": "PUT",
                        "headers": {"Content-Type": json.loads(req.content)["content_type"]},
                    }
                },
            )
        if ruta.endswith("/posts") and req.method == "POST":
            if self.post_responde is not None:
                return self.post_responde
            self.posts.append(json.loads(req.content))
            return httpx.Response(201, json={"id": f"P{len(self.posts):025d}"})
        return httpx.Response(200, json={})


def _lp(api: ApiFalsa) -> LinkPost:
    return LinkPost("lp_secreta", httpx.MockTransport(api))


def _imagen(tmp_path: Path, n: int = 2) -> list[Path]:
    rutas = []
    for i in range(n):
        r = tmp_path / f"s{i}.png"
        r.write_bytes(b"\x89PNG" + bytes(i))
        rutas.append(r)
    return rutas


def test_lista_y_resuelve_cuentas():
    api = ApiFalsa()
    lp = _lp(api)
    assert len(lp.cuentas()) == 3
    assert lp.resolver_cuentas([("instagram", "codeia"), ("linkedin", "Codeia")]) == {
        ("instagram", "codeia"): 11,
        ("linkedin", "Codeia"): 12,
    }
    assert api.peticiones[0].headers["authorization"] == "Bearer lp_secreta"
    with pytest.raises(ErrorLinkpost, match="no conectadas"):
        lp.resolver_cuentas([("tiktok", "nadie")])


def test_subida_en_dos_pasos_sin_clave_en_el_segundo(tmp_path):
    api = ApiFalsa()
    ids = [_lp(api).subir(r) for r in _imagen(tmp_path, 1)]
    assert ids == ["up1"]
    assert api.auth_a_subida == [None]


def test_borrador_de_carrusel_sin_consent_y_con_formato_de_la_cuenta(tmp_path):
    api = ApiFalsa()
    lp = _lp(api)
    cuentas = lp.resolver_cuentas([("instagram", "codeia")])
    adj = [lp.subir(r) for r in _imagen(tmp_path)]
    r = lp.crear_post(list(cuentas.values()), "texto", CUANDO, adj, None, True)
    cuerpo = api.posts[0]
    assert cuerpo["status"] == "draft" and "consent" not in cuerpo
    assert cuerpo["format"] == "carousel" and cuerpo["upload_ids"] == ["up1", "up2"]
    assert cuerpo["account_id"] == 11 and cuerpo["scheduled_at"] == "2026-12-01T10:00:00+00:00"
    assert ids_de_respuesta(r) == ["P" + "0" * 24 + "1"]


def test_publicar_de_verdad_lleva_consent_y_youtube_publico(tmp_path):
    api = ApiFalsa()
    lp = _lp(api)
    c = lp.resolver_cuentas([("youtube", "Canal")])
    video = tmp_path / "v.mp4"
    video.write_bytes(b"x")
    lp.crear_post(list(c.values()), "t", CUANDO, [lp.subir(video)], None, False)
    cuerpo = api.posts[0]
    assert cuerpo["consent"] is True and "status" not in cuerpo
    assert cuerpo["format"] == "video" and cuerpo["privacy_level"] == "public"


def test_422_incluye_los_errores_y_429_la_espera():
    lp = _lp(
        ApiFalsa(httpx.Response(422, json={"message": "Invalid", "errors": {"title": ["largo"]}}))
    )
    lp.resolver_cuentas([("instagram", "codeia")])
    with pytest.raises(ErrorLinkpost, match="title: largo") as e:
        lp.crear_post([11], "t", CUANDO, ["up1"])
    assert not isinstance(e.value, ErrorIncierto) and "lp_secreta" not in str(e.value)
    lp = _lp(ApiFalsa(httpx.Response(429, headers={"Retry-After": "30"}, json={"retry_after": 30})))
    with pytest.raises(ErrorLinkpost, match="30 s") as e:
        lp.crear_post([11], "t", CUANDO, ["up1"])
    assert e.value.espera == 30 and not isinstance(e.value, ErrorIncierto)


def test_un_corte_a_mitad_es_incierto():
    def corta(req):
        raise httpx.ReadTimeout("x")

    with pytest.raises(ErrorIncierto):
        LinkPost("lp_k", httpx.MockTransport(corta)).crear_post([1], "t", CUANDO, ["u"])


def test_borrar_borrador_y_cancelar_programado():
    api = ApiFalsa()
    lp = _lp(api)
    lp.borrar_post("abc")
    lp.borrar_post("def", programado=True)
    assert [(p.method, p.url.path) for p in api.peticiones] == [
        ("POST", "/api/v1/posts/abc/remove"),
        ("DELETE", "/api/v1/posts/def"),
    ]


def test_publicar_carrusel_con_linkpost_en_borrador(tmp_path):
    api = ApiFalsa()
    res = publicar_carrusel(
        _lp(api),
        {"instagram": "texto"},
        _imagen(tmp_path),
        ["a", "b"],
        "Titulo",
        CUANDO,
        True,
        tmp_path,
        {"instagram": [("instagram", "codeia")]},
    )
    assert res[0]["ok"] and res[0]["ids"][0].startswith("P")
    assert api.posts[0]["status"] == "draft"


def test_servicio_linkpost_en_destinos_y_publicador(tmp_path):
    ruta = destinos.ficha.fichero("destinos.toml", "prueba")
    ruta.write_text('servicio = "linkpost"\n' + ruta.read_text(), encoding="utf-8")
    assert destinos.servicio_de("prueba") == "linkpost"
    assert destinos.motivo_sin_servicio("prueba")  # sin LINKPOST_API_KEY no publica
    claves.guardar_claves("prueba", {"LINKPOST_API_KEY": "lp_abc"})
    assert destinos.motivo_sin_servicio("prueba") is None
    assert isinstance(publicador.publicador_de("prueba"), LinkPost)


@pytest.mark.parametrize(
    "respuesta",
    [[1, 2], {"data": {"upload_url": "https://almacen.test/f"}}, {"data": {"id": "up1"}}, {}],
)
def test_subir_con_respuesta_incompleta_da_error_claro(tmp_path, respuesta):
    lp = LinkPost(
        "lp_secreta", httpx.MockTransport(lambda req: httpx.Response(200, json=respuesta))
    )
    with pytest.raises(ErrorLinkpost, match="no devolvió el id ni la URL"):
        lp.subir(_imagen(tmp_path, 1)[0])


def test_el_short_pide_short_en_youtube_y_reel_sigue_pidiendo_video(tmp_path):
    api = ApiFalsa()
    lp = _lp(api)
    c = lp.resolver_cuentas([("youtube", "Canal"), ("instagram", "codeia")])
    video = tmp_path / "v.mp4"
    video.write_bytes(b"x")
    adj = [lp.subir(video)]
    yt, ig = c[("youtube", "Canal")], c[("instagram", "codeia")]
    lp.crear_post([yt], "t", CUANDO, adj, None, True, formato="short")
    lp.crear_post([yt], "t", CUANDO, adj, None, True)
    lp.crear_post([ig], "t", CUANDO, adj, None, True, formato="short")
    assert [p["format"] for p in api.posts] == ["short", "video", "reel"]


def test_el_texto_alternativo_va_como_alt_en_carruseles_y_no_en_documentos(tmp_path):
    api = ApiFalsa()
    lp = _lp(api)
    cuentas = lp.resolver_cuentas([("instagram", "codeia"), ("linkedin", "Codeia")])
    adj = [lp.subir(r) for r in _imagen(tmp_path)]
    ig, li = cuentas[("instagram", "codeia")], cuentas[("linkedin", "Codeia")]
    opciones = {"media_alt_text": ["uno", "x" * 1500], "document_title": "Título"}
    lp.crear_post([ig], "t", CUANDO, adj, opciones)
    assert api.posts[0]["alt"] == ["uno", "x" * 1000]
    lp.crear_post([li], "t", CUANDO, adj, opciones)
    assert "alt" not in api.posts[1] and "document_title" not in api.posts[1]
    lp.crear_post([ig], "t", CUANDO, adj, None)
    assert "alt" not in api.posts[2]
