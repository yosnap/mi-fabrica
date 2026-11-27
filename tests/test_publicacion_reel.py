from datetime import UTC, datetime
from pathlib import Path

from fabrica.orquestacion.flujo import _resumen_publicacion
from fabrica.publicacion.etiquetado import linea_voz_ia
from fabrica.publicacion.reel import publicar_reel, textos_reel
from tests.conftest import DESTINOS_REEL as REEL

CUANDO = datetime(2026, 11, 6, 8, 0, tzinfo=UTC)


class SocialBuFalso:
    def __init__(self, falla_en: str | None = None) -> None:
        self.subidas: list[str] = []
        self.posts: list[dict] = []
        self.falla_en = falla_en

    def resolver_cuentas(self, deseadas):
        return {d: len(d[0]) for d in deseadas}  # ids distintos por tipo de cuenta

    def subir(self, ruta: Path) -> str:
        self.subidas.append(ruta.name)
        return "token-video"

    def crear_post(
        self, cuentas, contenido, publicar_en, adjuntos=None, opciones=None, borrador=True
    ):
        if self.falla_en and str(cuentas[0]) == self.falla_en:
            raise RuntimeError("rechazado")
        self.posts.append(
            {"cuentas": cuentas, "contenido": contenido, "adjuntos": adjuntos, "borrador": borrador}
        )
        return {"posts": [{"id": 900 + len(self.posts)}]}


def test_el_texto_del_reel_lleva_el_titulo_y_la_nota_de_voz_en_cada_red():
    textos = textos_reel("¿Sabes lo que es un worktree?", REEL)
    assert set(textos) == set(REEL)
    assert all(t == f"¿Sabes lo que es un worktree?\n\n{linea_voz_ia()}" for t in textos.values())


def test_sube_el_video_una_vez_y_crea_un_borrador_por_red():
    sb = SocialBuFalso()
    anotado: list[dict] = []
    res = publicar_reel(
        sb, textos_reel("T", REEL), Path("reel.mp4"), CUANDO, True, REEL, registrar=anotado.append
    )
    assert sb.subidas == ["reel.mp4"]
    assert [r["red"] for r in res] == list(REEL) and all(r["ok"] for r in res)
    assert all(p["adjuntos"] == ["token-video"] and p["borrador"] is True for p in sb.posts)
    assert [a["red"] for a in anotado] == list(REEL)


def test_una_red_que_falla_no_impide_las_demas():
    cuenta_x = str(len("twitter.profile"))
    sb = SocialBuFalso(falla_en=cuenta_x)
    res = publicar_reel(sb, textos_reel("T", REEL), Path("reel.mp4"), CUANDO, True, REEL)
    assert {r["red"]: r["ok"] for r in res} == {red: red != "x" for red in REEL}
    assert {"youtube", "tiktok"} <= set(REEL)


def test_las_redes_ya_enviadas_no_se_repiten():
    sb = SocialBuFalso()
    res = publicar_reel(sb, {"x": "solo X"}, Path("reel.mp4"), CUANDO, True, REEL)
    assert [r["red"] for r in res] == ["x"] and len(sb.posts) == 1


def test_el_resumen_incluye_el_reel_y_sus_fallos():
    pub = {
        "modo": "borrador",
        "ok": ["instagram"],
        "fallidas": {},
        "inciertas": [],
        "reel": {
            "modo": "borrador",
            "ok": ["instagram", "facebook"],
            "fallidas": {"x": "boom"},
            "inciertas": [],
        },
    }
    texto = _resumen_publicacion(pub)
    assert "Reel en SocialBu: instagram, facebook." in texto
    assert "Fallaron del reel: x (boom)" in texto
