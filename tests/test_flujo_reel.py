"""El reel en el flujo: no es fatal, se previsualiza una sola vez y se muestra su texto."""

import pytest

from fabrica.canales.telegram import ErrorTelegram
from fabrica.orquestacion import flujo
from fabrica.publicacion.etiquetado import linea_voz_ia
from tests.test_flujo_fallos import Registro, _corrida


def _con_produccion(monkeypatch, decision="rechazado") -> Registro:
    reg = Registro(monkeypatch, decision=decision)
    reg.produccion_normal(monkeypatch)
    return reg


def test_con_reel_se_envia_el_video_una_vez_y_se_muestra_su_texto(monkeypatch):
    reg = _con_produccion(monkeypatch)
    assert _corrida() == "rechazado"
    assert reg.videos == [
        (
            "reel.mp4",
            "Vista previa del reel (0:41). No se envía a SocialBu hasta que lo revises y lo envíes tú.",
        )
    ]
    textos = next(m for m in reg.mensajes if m.startswith("Textos por red"))
    assert "REEL (Instagram, Facebook, X, YouTube y TikTok)" in textos and linea_voz_ia() in textos
    assert "¿Sabes lo que es un worktree?" in textos
    assert "Reel de 0:41 listo, voz: 500 caracteres." in reg.resumenes[0]


def test_si_el_reel_falla_se_avisa_y_la_corrida_sigue(monkeypatch):
    reg = _con_produccion(monkeypatch)

    def roto(run_id, consejo=None):
        raise RuntimeError("ElevenLabs caído")

    monkeypatch.setattr(flujo, "producir_reel", roto)
    assert _corrida() == "rechazado"
    assert reg.videos == []
    assert any("El reel no se ha podido producir" in m for m in reg.mensajes)
    textos = next(m for m in reg.mensajes if m.startswith("Textos por red"))
    assert "REEL" not in textos
    assert "Reel de" not in reg.resumenes[0]
    assert ("fallida", True) not in reg.estados


def test_un_fallo_del_texto_no_reenvia_el_video(monkeypatch):
    reg = _con_produccion(monkeypatch)
    original = reg._mensaje

    def mensaje(run_id, texto):
        if texto.startswith("Textos por red"):
            raise ErrorTelegram("sendMessage: timeout")
        return original(run_id, texto)

    monkeypatch.setattr(flujo, "enviar_mensaje", mensaje)
    assert _corrida() == "rechazado"
    assert len(reg.videos) == 1


def test_el_paso_de_video_solo_envia_el_video(monkeypatch, tmp_path):
    llamadas = []

    class Bot:
        def enviar_video(self, ruta, texto):
            llamadas.append(("video", ruta.name, texto))

        def enviar_texto(self, texto):
            llamadas.append(("texto", texto))

    monkeypatch.setattr(flujo, "_bot", lambda: Bot())
    assert flujo.enviar_video("r1", str(tmp_path / "reel.mp4"), "pie") is True
    assert llamadas == [("video", "reel.mp4", "pie")]


def test_cancelar_el_flujo_no_se_confunde_con_un_fallo_del_reel(monkeypatch):
    _con_produccion(monkeypatch)

    def cancelado(run_id, consejo=None):
        raise flujo.CANCELACIONES[0]("r1")

    monkeypatch.setattr(flujo, "producir_reel", cancelado)
    with pytest.raises(flujo.CANCELACIONES):
        _corrida()


def test_la_corrida_pasa_el_consejo_de_la_idea_al_reel(monkeypatch):
    _con_produccion(monkeypatch)
    consejo = "Pide al agente el test que falla antes del código y no toques nada hasta verlo"
    monkeypatch.setattr(
        flujo, "elegir_idea", lambda r: {"titulo": "T", "fuentes": [], "consejo": consejo}
    )
    recibidos = []

    def reel(run_id, consejo=None):
        recibidos.append(consejo)
        raise RuntimeError("sin reel en este test")

    monkeypatch.setattr(flujo, "producir_reel", reel)
    assert _corrida() == "rechazado"
    assert recibidos == [consejo]
