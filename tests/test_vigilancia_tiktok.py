import json

import pytest

from fabrica.vigilancia.modelos import ErrorFuente
from fabrica.vigilancia.tiktok import TikTok, usuario_valido

PERFIL = {
    "title": "midudev",
    "entries": [
        {
            "id": "7704834703446117662",
            "channel": "midudev",
            "description": "Claude Code en 60 segundos #ia",
            "timestamp": 1793921629,
            "view_count": 427500,
            "like_count": 5800,
            "comment_count": 2230,
            "webpage_url": "https://www.tiktok.com/@midudev/video/7704834703446117662",
        },
        {"id": "7704834703446117663"},
    ],
}


def ejecutor(salida: str, llamadas: list | None = None):
    def ejecutar(args: list[str]) -> str:
        if llamadas is not None:
            llamadas.append(args)
        return salida

    return ejecutar


def test_piezas_con_metricas_y_campos_ausentes():
    llamadas: list = []
    piezas = TikTok(ejecutor(json.dumps(PERFIL), llamadas)).piezas_recientes("@midudev")
    a, b = piezas
    assert (a.plataforma, a.id_externo, a.vistas, a.likes, a.comentarios) == (
        "tiktok",
        "7704834703446117662",
        427500,
        5800,
        2230,
    )
    assert a.publicado is not None and a.titulo.startswith("Claude Code")
    assert b.vistas is None and b.publicado is None
    assert b.url.endswith("/@midudev/video/7704834703446117663")
    assert llamadas[0][-1] == "https://www.tiktok.com/@midudev"


def test_candidato_toma_nombre_del_perfil():
    c = TikTok(ejecutor(json.dumps(PERFIL))).candidato("MiduDev")
    assert (c.plataforma, c.identificador, c.nombre) == ("tiktok", "midudev", "@MiduDev")


@pytest.mark.parametrize("malo", ["", "a", "--exec=ls", "https://x.com/a", "a b", "@" + "x" * 30])
def test_usuario_no_valido_se_rechaza(malo):
    with pytest.raises(ErrorFuente):
        usuario_valido(malo)


def test_respuesta_que_no_es_json_es_fallo_de_la_fuente():
    with pytest.raises(ErrorFuente, match="JSON"):
        TikTok(ejecutor("<html>")).piezas_recientes("midudev")


def test_entrada_rota_es_fallo_de_la_fuente_no_error():
    with pytest.raises(ErrorFuente):
        TikTok(ejecutor(json.dumps({"entries": [{"sin_id": 1}]}))).piezas_recientes("midudev")


def test_fallo_de_yt_dlp_se_propaga_como_error_de_fuente():
    def falla(args: list[str]) -> str:
        raise ErrorFuente("tiktok: yt-dlp falló (HTTP 403)")

    with pytest.raises(ErrorFuente, match="403"):
        TikTok(falla).piezas_recientes("midudev")
