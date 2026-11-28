import httpx
import pytest

from fabrica.vigilancia.modelos import ErrorFuente
from fabrica.vigilancia.reddit import Reddit
from fabrica.vigilancia.youtube import YouTube


def http(manejar) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(manejar))


def test_youtube_sin_clave_no_arranca():
    with pytest.raises(ErrorFuente, match="YOUTUBE_API_KEY"):
        YouTube("")


def test_youtube_busca_canales_con_suscriptores():
    def manejar(req: httpx.Request) -> httpx.Response:
        if req.url.path.endswith("/search"):
            assert req.url.params["type"] == "channel"
            return httpx.Response(200, json={"items": [{"id": {"channelId": "UCabc"}}]})
        return httpx.Response(
            200,
            json={
                "items": [
                    {
                        "id": "UCabc",
                        "snippet": {"title": "Canal IA", "description": "Agentes y automatización"},
                        "statistics": {"subscriberCount": "12345"},
                    }
                ]
            },
        )

    [c] = YouTube("clave", http(manejar)).buscar_canales("agentes ia")
    assert (c.plataforma, c.identificador, c.nombre, c.seguidores) == (
        "youtube",
        "UCabc",
        "Canal IA",
        12345,
    )
    assert c.url == "https://www.youtube.com/channel/UCabc"


def test_youtube_oculta_suscriptores_si_el_canal_los_esconde():
    def manejar(req: httpx.Request) -> httpx.Response:
        if req.url.path.endswith("/search"):
            return httpx.Response(200, json={"items": [{"id": {"channelId": "UCx"}}]})
        return httpx.Response(
            200,
            json={
                "items": [
                    {
                        "id": "UCx",
                        "snippet": {"title": "X"},
                        "statistics": {"hiddenSubscriberCount": True},
                    }
                ]
            },
        )

    assert YouTube("k", http(manejar)).buscar_canales("x")[0].seguidores is None


def test_youtube_piezas_recientes_usan_la_lista_de_subidas():
    vistas: list[str] = []

    def manejar(req: httpx.Request) -> httpx.Response:
        vistas.append(req.url.path.rsplit("/", 1)[-1])
        if req.url.path.endswith("/playlistItems"):
            assert req.url.params["playlistId"] == "UUabc"
            return httpx.Response(200, json={"items": [{"contentDetails": {"videoId": "v1"}}]})
        return httpx.Response(
            200,
            json={
                "items": [
                    {
                        "id": "v1",
                        "snippet": {"title": "Mi vídeo", "publishedAt": "2026-11-01T10:00:00Z"},
                        "statistics": {"viewCount": "1000", "likeCount": "50", "commentCount": "7"},
                    }
                ]
            },
        )

    [p] = YouTube("k", http(manejar)).piezas_recientes("UCabc")
    assert (p.id_externo, p.titulo, p.vistas, p.likes, p.comentarios) == (
        "v1",
        "Mi vídeo",
        1000,
        50,
        7,
    )
    assert p.publicado is not None and p.publicado.year == 2026
    assert p.descripcion == ""  # un vídeo sin descripción en la respuesta no rompe


def test_youtube_piezas_recientes_traen_la_descripcion():
    def manejar(req: httpx.Request) -> httpx.Response:
        if req.url.path.endswith("/playlistItems"):
            return httpx.Response(200, json={"items": [{"contentDetails": {"videoId": "v1"}}]})
        snippet = {"title": "T", "publishedAt": "2026-11-01T10:00:00Z", "description": "Qué hay"}
        return httpx.Response(
            200, json={"items": [{"id": "v1", "snippet": snippet, "statistics": {}}]}
        )

    [p] = YouTube("k", http(manejar)).piezas_recientes("UCabc")
    assert p.descripcion == "Qué hay"


def test_youtube_rechaza_un_identificador_que_no_es_de_canal():
    with pytest.raises(ErrorFuente, match="no válido"):
        YouTube("k", http(lambda r: httpx.Response(200, json={}))).piezas_recientes("@alguien")


def test_youtube_el_error_no_incluye_la_clave():
    cliente = http(lambda r: httpx.Response(403, json={"error": {"message": "cuota agotada"}}))
    with pytest.raises(ErrorFuente) as e:
        YouTube("CLAVE-SECRETA", cliente).buscar_canales("x")
    assert "CLAVE-SECRETA" not in str(e.value)
    assert "403" in str(e.value)


def test_reddit_busca_subreddits_y_omite_los_para_adultos():
    datos = {
        "data": {
            "children": [
                {
                    "data": {
                        "display_name": "ClaudeAI",
                        "public_description": "IA",
                        "subscribers": 500,
                    }
                },
                {"data": {"display_name": "nsfw", "over18": True}},
            ]
        }
    }
    cs = Reddit(http(lambda r: httpx.Response(200, json=datos))).buscar_subreddits("claude")
    assert [(c.identificador, c.nombre, c.seguidores) for c in cs] == [
        ("claudeai", "r/ClaudeAI", 500)
    ]


def test_reddit_piezas_recientes_sin_vistas():
    datos = {
        "data": {
            "children": [
                {
                    "data": {
                        "id": "abc",
                        "title": "Truco",
                        "permalink": "/r/x/comments/abc/truco/",
                        "created_utc": 1_762_000_000,
                        "score": 120,
                        "num_comments": 15,
                    }
                }
            ]
        }
    }
    [p] = Reddit(http(lambda r: httpx.Response(200, json=datos))).piezas_recientes("x")
    assert (p.id_externo, p.vistas, p.likes, p.comentarios) == ("abc", None, 120, 15)
    assert p.url == "https://www.reddit.com/r/x/comments/abc/truco/"


@pytest.mark.parametrize("codigo", [403, 429])
def test_reddit_bloqueado_es_un_error_de_fuente(codigo):
    with pytest.raises(ErrorFuente, match=str(codigo)):
        Reddit(http(lambda r: httpx.Response(codigo))).buscar_subreddits("x")


def test_youtube_un_video_sin_estadisticas_es_un_fallo_de_la_fuente():
    def manejar(req: httpx.Request) -> httpx.Response:
        if req.url.path.endswith("/playlistItems"):
            return httpx.Response(200, json={"items": [{"contentDetails": {"videoId": "v1"}}]})
        return httpx.Response(200, json={"items": [{"id": "v1", "snippet": {"title": "t"}}]})

    with pytest.raises(ErrorFuente, match="respuesta inesperada"):
        YouTube("k", http(manejar)).piezas_recientes("UCabc")


def test_youtube_cuerpo_no_json_es_un_fallo_de_la_fuente():
    with pytest.raises(ErrorFuente, match="no es JSON"):
        YouTube("k", http(lambda r: httpx.Response(200, text="<html>"))).buscar_canales("x")
