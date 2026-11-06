import pytest

from fabrica.orquestacion import video_largo as flujo

FICHA = {"titulo": "T", "resumen": "R", "etiquetas": []}


class Registro:
    def __init__(self, monkeypatch: pytest.MonkeyPatch, miniatura_falla: bool = False):
        self.pasos: list[str] = []
        self.mensajes: list[str] = []
        self.subidas: list[tuple] = []
        poner = monkeypatch.setattr
        poner(flujo, "preparar_paso", lambda r: self.pasos.append("preparar"))
        poner(flujo, "paso_skill", lambda r, n: self.pasos.append(n))
        poner(flujo, "mapa_paso", lambda r: self.pasos.append("mapa"))
        poner(flujo, "ficha_paso", lambda r: FICHA)

        def miniatura(r, f):
            if miniatura_falla:
                raise RuntimeError("sin foto")
            return "/m.jpg"

        poner(flujo, "miniatura_paso", miniatura)

        def subir(r, titulo, mini):
            self.subidas.append((titulo, mini))
            return "AVISO"

        poner(flujo, "subir_paso", subir)
        poner(flujo, "enviar_mensaje", lambda i, t: self.mensajes.append(t))


def test_el_mapa_va_entre_el_analisis_y_el_montaje(monkeypatch):
    r = Registro(monkeypatch)
    assert flujo._procesar("/v.mp4", "id") == "AVISO"
    esperado = ["preparar", *flujo.PASOS_ANALISIS, "mapa", *flujo.PASOS_MONTAJE]
    assert r.pasos == esperado
    assert r.pasos.index("transcribir") < r.pasos.index("mapa") < r.pasos.index("montar")
    assert (
        r.pasos.index("sensibles") < r.pasos.index("cortar-sensibles") < r.pasos.index("exportar")
    )
    assert r.subidas == [("T", "/m.jpg")]
    assert r.mensajes == ["AVISO"]


def test_sin_miniatura_el_video_se_sube_igual(monkeypatch):
    r = Registro(monkeypatch, miniatura_falla=True)
    flujo._procesar("/v.mp4", "id")
    assert r.subidas == [("T", "")]


def test_un_fallo_avisa_y_se_propaga(monkeypatch):
    r = Registro(monkeypatch)

    def roto(ruta, nombre):
        raise RuntimeError("Whisper no arranca")

    monkeypatch.setattr(flujo, "paso_skill", roto)
    monkeypatch.setattr(flujo.DBOS, "workflow_id", "id", raising=False)
    with pytest.raises(RuntimeError):
        flujo.procesar_video_largo.__wrapped__("/v.mp4")
    assert "Whisper no arranca" in r.mensajes[0]
    assert "v.mp4" in r.mensajes[0]
