from datetime import UTC, datetime

from fabrica.vigilancia.cuentas_web import usuarios_en_texto
from fabrica.vigilancia.enlaces import cuentas_enlazadas
from fabrica.vigilancia.modelos import Competidor, ErrorFuente, Pieza

CANALES = [
    Competidor(1, "youtube", "UCaaa", "Canal A", "https://youtube.com/channel/UCaaa"),
    Competidor(2, "youtube", "UCbbb", "Canal B", "https://youtube.com/channel/UCbbb"),
]
TEXTOS = {
    "UCaaa": "Sígueme en https://www.tiktok.com/@midudev y https://tiktok.com/@muerta_cuenta",
    "UCbbb": (
        "TikTok: tiktok.com/@MiduDev y tiktok.com/@ya_vista. X: https://x.com/yo_mismo "
        "Instagram: https://www.instagram.com/yo.mismo/ y https://instagram.com/reel/abc"
    ),
}


def pieza(usuario: str) -> Pieza:
    return Pieza(
        "tiktok", "1", f"https://t/{usuario}", "t", datetime(2026, 11, 1, tzinfo=UTC), 1000
    )


def piezas(usuario: str, maximo: int) -> list[Pieza]:
    if usuario == "muerta_cuenta":
        raise ErrorFuente("tiktok: yt-dlp falló")
    return [pieza(usuario)]


def test_propone_cuentas_vivas_nuevas_sin_repetir_y_cita_quien_las_enlaza():
    nuevas, fallos = cuentas_enlazadas(
        CANALES, TEXTOS.__getitem__, piezas, {"tiktok": {"ya_vista"}}
    )
    assert fallos == []
    por_red = {(c.plataforma, c.identificador): m for c, m in nuevas}
    assert set(por_red) == {("tiktok", "midudev"), ("x", "yo_mismo"), ("instagram", "yo.mismo")}
    assert "Canal A, Canal B" in por_red[("tiktok", "midudev")]
    assert "1 vídeos recientes" in por_red[("tiktok", "midudev")]
    assert por_red[("x", "yo_mismo")] == "La enlaza Canal B en YouTube, que ya vigilas."
    urls = {c.identificador: c.url for c, _ in nuevas}
    assert urls["yo_mismo"] == "https://x.com/yo_mismo"


def test_un_canal_que_falla_se_anota_y_los_demas_siguen():
    def textos(canal: str) -> str:
        if canal == "UCaaa":
            raise ErrorFuente("youtube channels: HTTP 403")
        return TEXTOS[canal]

    nuevas, fallos = cuentas_enlazadas(CANALES, textos, piezas, {})
    assert "ya_vista" in [c.identificador for c, _ in nuevas]
    assert fallos == ["Canal A: youtube channels: HTTP 403"]


def test_tiktok_sin_videos_o_desactivado_no_se_propone():
    sin_videos, _ = cuentas_enlazadas(CANALES, TEXTOS.__getitem__, lambda u, n: [], {})
    desactivado, _ = cuentas_enlazadas(CANALES, TEXTOS.__getitem__, None, {})
    for nuevas in (sin_videos, desactivado):
        assert {c.plataforma for c, _ in nuevas} == {"x", "instagram"}


def test_enlaces_en_texto_libre():
    texto = "mira netflix.com/series y box.com/ok; X: twitter.com/yo_x. Insta: instagram.com/p/xyz"
    assert usuarios_en_texto("x", texto) == ["yo_x"]
    assert usuarios_en_texto("instagram", texto) == []
