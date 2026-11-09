from datetime import UTC, datetime

from fabrica.vigilancia.enlaces import tiktok_enlazados
from fabrica.vigilancia.modelos import Competidor, ErrorFuente, Pieza

CANALES = [
    Competidor(1, "youtube", "UCaaa", "Canal A", "https://youtube.com/channel/UCaaa"),
    Competidor(2, "youtube", "UCbbb", "Canal B", "https://youtube.com/channel/UCbbb"),
]
TEXTOS = {
    "UCaaa": "Sígueme en https://www.tiktok.com/@midudev y https://tiktok.com/@muerta_cuenta",
    "UCbbb": "TikTok: tiktok.com/@MiduDev y tiktok.com/@ya_vista. Web: https://x.com/yo",
}


def pieza(usuario: str) -> Pieza:
    return Pieza(
        "tiktok", "1", f"https://t/{usuario}", "t", datetime(2026, 11, 1, tzinfo=UTC), 1000
    )


def piezas(usuario: str, maximo: int) -> list[Pieza]:
    if usuario == "muerta_cuenta":
        raise ErrorFuente("tiktok: yt-dlp falló")
    return [pieza(usuario)]


def test_propone_solo_cuentas_vivas_nuevas_y_sin_repetir_y_cita_quien_las_enlaza():
    nuevas, fallos = tiktok_enlazados(CANALES, TEXTOS.__getitem__, piezas, {"ya_vista"})
    assert fallos == []
    [(candidato, motivo)] = nuevas
    assert (candidato.identificador, candidato.nombre) == ("midudev", "@midudev")
    assert candidato.url == "https://www.tiktok.com/@midudev"
    assert "Canal A, Canal B" in motivo and "1 vídeos recientes" in motivo


def test_un_canal_que_falla_se_anota_y_los_demas_siguen():
    def textos(canal: str) -> str:
        if canal == "UCaaa":
            raise ErrorFuente("youtube channels: HTTP 403")
        return TEXTOS[canal]

    nuevas, fallos = tiktok_enlazados(CANALES, textos, piezas, set())
    assert [c.identificador for c, _ in nuevas] == ["midudev", "ya_vista"]
    assert fallos == ["Canal A: youtube channels: HTTP 403"]


def test_cuenta_sin_videos_no_se_propone():
    nuevas, _ = tiktok_enlazados(CANALES, TEXTOS.__getitem__, lambda u, n: [], set())
    assert nuevas == []
