import pytest

from fabrica.orquestacion import video_largo as flujo

FICHA = {"titulo": "T", "resumen": "R", "etiquetas": []}


class Registro:
    def __init__(self, monkeypatch: pytest.MonkeyPatch, miniatura_falla: bool = False):
        self.pasos: list[str] = []
        self.mensajes: list[str] = []
        self.subidas: list[tuple] = []
        self.shorts: list[tuple] = []
        self.shorts_fallan = False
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
        poner(flujo, "destino_paso", lambda r: "/destino")

        def shorts(destino, flujo_id):
            self.shorts.append((destino, flujo_id))
            if self.shorts_fallan:
                raise RuntimeError("sin voz")

        poner(flujo, "generar_shorts", shorts)
        poner(flujo, "enviar_mensaje", lambda i, t: self.mensajes.append(t))
        poner(flujo, "shorts_activos_paso", lambda: flujo.cargar().shorts_automaticos)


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


def test_los_shorts_salen_despues_de_subir_y_avisar(monkeypatch):
    monkeypatch.setenv("SHORTS_AUTOMATICOS", "true")
    r = Registro(monkeypatch)
    flujo._procesar("/v.mp4", "id")
    assert r.shorts == [("/destino", "id")]
    assert r.mensajes == ["AVISO"]


def test_por_defecto_no_se_producen_shorts(monkeypatch):
    monkeypatch.delenv("SHORTS_AUTOMATICOS", raising=False)
    r = Registro(monkeypatch)
    assert flujo._procesar("/v.mp4", "id") == "AVISO"
    assert r.shorts == []
    assert r.mensajes == ["AVISO"]


def test_un_fallo_de_los_shorts_no_tumba_el_video_ya_subido(monkeypatch):
    monkeypatch.setenv("SHORTS_AUTOMATICOS", "true")
    r = Registro(monkeypatch)
    r.shorts_fallan = True
    assert flujo._procesar("/v.mp4", "id") == "AVISO"
    assert "shorts" in r.mensajes[-1]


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


def test_el_interruptor_de_los_shorts_se_lee_en_un_paso_registrado():
    """El paso es de DBOS: su resultado queda guardado y, al recuperarse el flujo, no se vuelve a leer el
    ajuste. Sin esto, cambiar el interruptor con un vídeo a medias rompería la recuperación."""
    import inspect

    paso = flujo.shorts_activos_paso
    assert "dbos_func_decorator_info" in vars(
        paso
    )  # lo marca @DBOS.step() y DBOS registra su resultado
    fuente = inspect.getsource(flujo._shorts_no_fatal)
    assert "shorts_activos_paso()" in fuente and "cargar()" not in fuente


def test_con_el_interruptor_cambiado_a_media_corrida_se_sigue_el_valor_registrado(monkeypatch):
    r = Registro(monkeypatch)
    monkeypatch.setattr(flujo, "shorts_activos_paso", lambda: False)  # valor ya registrado
    monkeypatch.setenv("SHORTS_AUTOMATICOS", "true")  # Paulo lo enciende después
    flujo._procesar("/v.mp4", "id")
    assert r.shorts == []
