"""El flujo ante fallos: marca la corrida como fallida, avisa y no cae por un aviso que no llega."""

from types import SimpleNamespace

import pytest

from fabrica.canales.telegram import ErrorTelegram
from fabrica.orquestacion import flujo
from fabrica.publicacion.reel import textos_reel
from tests.conftest import REDES_REEL


class Registro:
    """Sustituye los pasos del flujo y apunta lo que reciben."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch, decision: str | None = "rechazado"):
        self.estados: list[tuple] = []
        self.mensajes: list[str] = []
        self.descartadas: list[str] = []
        self.resumenes: list[str] = []
        self.videos: list[tuple[str, str]] = []
        self.decision = decision
        poner = monkeypatch.setattr
        poner(flujo, "registrar_run", lambda *a: None)
        poner(flujo, "tomar_instantanea", lambda *a: None)
        poner(
            flujo,
            "marcar_estado",
            lambda r, e, terminado=False: self.estados.append((e, terminado)),
        )
        poner(flujo, "enviar_mensaje", self._mensaje)
        self.devueltas = []
        poner(flujo, "devolver_idea", self.devueltas.append)
        poner(flujo, "enviar_video", self._video)
        poner(flujo, "guardar_textos_reel", lambda r, t: textos_reel(t, REDES_REEL))
        poner(flujo, "linea_coste", lambda r: "Coste de la corrida: 0.1234 USD")
        poner(flujo, "descartar_publicaciones", self.descartadas.append)
        poner(flujo, "guardar_aprobacion", lambda *a: None)
        poner(flujo, "cargar", lambda: SimpleNamespace(dias_caducidad_aprobacion=1))
        poner(flujo.DBOS, "recv", lambda *a, **k: {"decision": self.decision})

    def _mensaje(self, run_id: str, texto: str) -> bool:
        self.mensajes.append(texto)
        return True

    def _video(self, run_id: str, ruta: str, texto: str) -> bool:
        self.videos.append((ruta, texto))
        return True

    def produccion_normal(self, monkeypatch: pytest.MonkeyPatch) -> None:
        poner = monkeypatch.setattr
        poner(flujo, "elegir_idea", lambda r: {"titulo": "T", "fuentes": []})
        poner(
            flujo,
            "escribir_guion",
            lambda r, a: {
                "notas": {"a": 8},
                "aprobado": True,
                "enfoque": "e",
                "hook": "h",
                "version": 1,
                "problemas": [],
            },
        )
        poner(
            flujo,
            "producir_carrusel",
            lambda r: {"rutas": ["a.png"], "pie_de_post": "p", "diapositivas": 1, "textos": []},
        )
        poner(flujo, "producir_textos", lambda *a: {"x": "texto"})
        poner(flujo, "producir_miniaturas", lambda *a: {"rutas": [], "resumen": "r"})
        poner(flujo, "producir_guia", lambda *a: {"ruta": "g.pdf", "titulo": "G"})
        poner(
            flujo,
            "producir_reel",
            lambda r, consejo=None: {
                "ruta": "reel.mp4",
                "duracion": 41.4,
                "caracteres_voz": 500,
                "avisos": [],
                "titulo": "¿Sabes lo que es un worktree?",
            },
        )
        poner(
            flujo,
            "pedir_aprobacion",
            lambda r, resumen, con_video=False: self.resumenes.append(resumen) or True,
        )


def _corrida():
    return flujo.corre_la_fabrica.__wrapped__("fabrica-2026-11-04", "2026-11-04")


def test_si_un_paso_falla_la_corrida_queda_fallida_y_se_avisa(monkeypatch):
    reg = Registro(monkeypatch)

    def investigar_roto(run_id):
        raise RuntimeError("Brave no responde")

    monkeypatch.setattr(flujo, "elegir_idea", investigar_roto)
    with pytest.raises(RuntimeError, match="Brave no responde"):
        _corrida()
    assert reg.estados[-1] == ("fallida", True)
    assert reg.devueltas == ["fabrica-2026-11-04"]
    assert len(reg.mensajes) == 1
    assert "falló" in reg.mensajes[0] and "Brave no responde" in reg.mensajes[0]
    assert "--forzar" in reg.mensajes[0]


def test_un_fallo_al_anotar_el_estado_no_oculta_el_error_original(monkeypatch):
    reg = Registro(monkeypatch)
    monkeypatch.setattr(flujo, "elegir_idea", lambda r: 1 / 0)

    def marcar_roto(run_id, estado, terminado=False):
        if estado == "fallida":
            raise OSError("base de datos caída")

    monkeypatch.setattr(flujo, "marcar_estado", marcar_roto)
    with pytest.raises(ZeroDivisionError):
        _corrida()
    assert len(reg.mensajes) == 1


def test_los_avisos_de_telegram_que_fallan_no_tumban_la_corrida(monkeypatch):
    reg = Registro(monkeypatch, decision="rechazado")
    reg.produccion_normal(monkeypatch)

    def telegram_caido(*a):
        raise ErrorTelegram("sendMessage: timeout")

    for paso in (
        "enviar_mensaje",
        "enviar_album",
        "enviar_documento",
        "enviar_video",
        "pedir_aprobacion",
    ):
        monkeypatch.setattr(flujo, paso, telegram_caido)
    assert _corrida() == "rechazado"
    assert reg.estados[-1] == ("archivada", True)
    assert ("fallida", True) not in reg.estados


def test_al_rechazar_se_descartan_las_publicaciones_pendientes(monkeypatch):
    reg = Registro(monkeypatch, decision="rechazado")
    reg.produccion_normal(monkeypatch)
    assert _corrida() == "rechazado"
    assert reg.descartadas == ["fabrica-2026-11-04"]


def test_al_rechazar_la_idea_vuelve_a_guardada(monkeypatch):
    reg = Registro(monkeypatch, decision="rechazado")
    reg.produccion_normal(monkeypatch)
    assert _corrida() == "rechazado"
    assert reg.devueltas == ["fabrica-2026-11-04"]


def _sin_envio(monkeypatch):
    def prohibido(*a):
        raise AssertionError("aprobar no debe enviar nada a SocialBu")

    monkeypatch.setattr(flujo, "publicar", prohibido)


def test_al_aprobar_la_idea_no_se_devuelve(monkeypatch):
    reg = Registro(monkeypatch, decision="aprobado")
    reg.produccion_normal(monkeypatch)
    _sin_envio(monkeypatch)
    assert _corrida() == "aprobado"
    assert reg.devueltas == []


def test_aprobar_no_envia_nada_y_dice_como_enviarlo_tras_revisar(monkeypatch):
    reg = Registro(monkeypatch, decision="aprobado")
    reg.produccion_normal(monkeypatch)
    _sin_envio(monkeypatch)
    monkeypatch.setattr(flujo, "motivo_sin_servicio", lambda perfil: None)
    assert _corrida() == "aprobado"
    assert reg.estados[-1] == ("aprobada", True)
    assert "No se ha enviado nada" in reg.mensajes[-1]
    assert "fabrica enviar fabrica-2026-11-04" in reg.mensajes[-1]


def test_aprobar_en_un_perfil_sin_servicio_lo_dice_y_recomienda_configurarlo(monkeypatch):
    reg = Registro(monkeypatch, decision="aprobado")
    reg.produccion_normal(monkeypatch)
    _sin_envio(monkeypatch)
    monkeypatch.setattr(flujo, "motivo_sin_servicio", lambda perfil: "sin destinos.toml")
    assert _corrida() == "aprobado"
    assert reg.estados[-1] == ("aprobada", True)
    assert "no tiene servicio de publicación" in reg.mensajes[-1]
    assert "artefactos/fabrica-2026-11-04/" in reg.mensajes[-1]
    assert "configurar un servicio" in reg.mensajes[-1]
    assert "fabrica enviar" not in reg.mensajes[-1]


class EstadosFalsos:
    """Imita `tomar_para_enviar` y `actualizar_estado` sobre un diccionario."""

    def __init__(self, monkeypatch, estados: dict[str, str]):
        self.estados, self.cambios = estados, []
        monkeypatch.setattr(flujo.repo, "tomar_para_enviar", self.tomar)
        monkeypatch.setattr(flujo.repo, "actualizar_estado", self.actualizar)
        monkeypatch.setattr(flujo.repo, "titulo_elegido", lambda run_id: "Título")

    def tomar(self, run_id, desde):
        antes = self.estados.get(run_id)
        if antes not in desde:
            return None
        self.estados[run_id] = "publicando"
        return antes

    def actualizar(self, run_id, estado, terminado=False):
        self.estados[run_id] = estado
        self.cambios.append((run_id, estado, terminado))


@pytest.mark.parametrize(
    ("pub", "estado_final"),
    [
        ({"modo": "borrador", "ok": ["x"], "fallidas": {"ig": "e"}, "inciertas": []}, "completada"),
        ({"modo": "borrador", "ok": [], "fallidas": {"ig": "e"}, "inciertas": []}, "fallida"),
        ({"modo": "borrador", "ok": [], "fallidas": {}, "inciertas": ["ig"]}, "fallida"),
    ],
)
def test_enviar_solo_va_con_una_corrida_aprobada_y_deja_el_estado_de_lo_que_salio(
    monkeypatch, pub, estado_final
):
    e = EstadosFalsos(
        monkeypatch, {"r": "aprobada", "otra": "esperando_aprobacion", "ya": "publicando"}
    )
    enviados = []
    monkeypatch.setattr(flujo, "publicar", lambda *a: enviados.append(a) or pub)
    for run_id in ("otra", "ya", "no-existe"):
        with pytest.raises(ValueError, match="no está aprobada"):
            flujo.enviar_corrida(run_id)
    assert enviados == []
    assert "Borradores creados" in flujo.enviar_corrida("r")
    assert enviados == [("r", "Título")]
    assert e.estados["r"] == estado_final


def test_si_el_envio_se_corta_la_corrida_vuelve_a_su_estado_y_se_puede_relanzar(monkeypatch):
    e = EstadosFalsos(monkeypatch, {"r": "aprobada"})

    def corta(*a):
        raise KeyboardInterrupt

    monkeypatch.setattr(flujo, "publicar", corta)
    with pytest.raises(KeyboardInterrupt):
        flujo.enviar_corrida("r")
    assert e.estados["r"] == "aprobada"
    ok = {"modo": "borrador", "ok": ["x"], "fallidas": {}, "inciertas": []}
    monkeypatch.setattr(flujo, "publicar", lambda *a: ok)
    flujo.enviar_corrida("r")
    assert e.estados["r"] == "completada"


def test_un_short_aprobado_se_envia_con_su_propio_envio(monkeypatch):
    from fabrica.orquestacion import shorts

    e = EstadosFalsos(monkeypatch, {"short-ab-1": "aprobada"})
    monkeypatch.setattr(flujo, "publicar", lambda *a: 1 / 0)
    monkeypatch.setattr(
        shorts,
        "publicar_short",
        lambda r: {"modo": "borrador", "ok": ["youtube"], "fallidas": {}, "inciertas": []},
    )
    assert "youtube" in flujo.enviar_corrida("short-ab-1")
    assert e.estados["short-ab-1"] == "completada"


def test_los_estados_que_escribe_el_codigo_los_admite_la_base():
    import re
    from pathlib import Path

    ultima = sorted(Path("migraciones").glob("*.sql"))
    texto = "".join(p.read_text(encoding="utf-8") for p in ultima)
    checks = re.findall(r"runs_estado_check\s+check \(estado in \(([^)]*)\)", texto)
    admitidos = set(re.findall(r"'(\w+)'", checks[-1]))
    for estado in ("aprobada", "publicando", "completada", "fallida", "esperando_aprobacion"):
        assert estado in admitidos


def test_el_resumen_pide_revisar_las_redes_inciertas():
    pub = {"modo": "borrador", "ok": ["x"], "fallidas": {}, "inciertas": ["instagram"]}
    assert "instagram" in flujo._resumen_publicacion(pub)
    assert "incierto" in flujo._resumen_publicacion(pub)


def test_el_resumen_de_aprobacion_incluye_el_coste_de_la_corrida(monkeypatch):
    reg = Registro(monkeypatch)
    reg.produccion_normal(monkeypatch)
    _corrida()
    assert "Coste de la corrida: 0.1234 USD" in reg.resumenes[0]


def test_aprobar_sin_video_descarta_solo_el_reel(monkeypatch):
    reg = Registro(monkeypatch, decision="aprobado_sin_video")
    reg.produccion_normal(monkeypatch)
    descartes: list[tuple] = []
    monkeypatch.setattr(flujo, "descartar_publicaciones", lambda *a: descartes.append(a))
    _sin_envio(monkeypatch)
    assert _corrida() == "aprobado_sin_video"
    assert descartes == [("fabrica-2026-11-04", "reel")]


def test_un_fallo_del_reel_no_tumba_el_carrusel_ya_enviado(monkeypatch):
    ajustes = SimpleNamespace(
        hora_publicacion="09:00", zona_horaria="Europe/Madrid", publicacion_modo="borrador"
    )
    monkeypatch.setattr(flujo, "cargar", lambda: ajustes)
    ok = {"modo": "borrador", "ok": ["x"], "fallidas": {}, "inciertas": []}
    monkeypatch.setattr(flujo, "_enviar_carrusel", lambda *a: dict(ok))
    monkeypatch.setattr(flujo, "enviar_reel", lambda *a: 1 / 0)
    resultado = flujo.publicar.__wrapped__("r", "t")
    assert resultado["ok"] == ["x"]
    assert set(resultado["reel"]["fallidas"]) == {"reel"}
    assert not flujo._publicacion_fallida(resultado)


def test_sin_ideas_guardadas_no_se_produce_y_se_avisa(monkeypatch):
    reg = Registro(monkeypatch)
    monkeypatch.setattr(flujo, "elegir_idea", lambda r: None)
    assert _corrida() == "sin_ideas"
    assert reg.estados[-1] == ("archivada", True)
    assert "no hay ideas guardadas" in reg.mensajes[0].lower()


def _guion_suspenso(monkeypatch, producir_aunque_no_pase: bool):
    reg = Registro(monkeypatch, decision="rechazado")
    reg.produccion_normal(monkeypatch)
    monkeypatch.setattr(
        flujo,
        "escribir_guion",
        lambda r, a: {
            "enfoque": "e",
            "hook": "h",
            "version": 3,
            "aprobado": False,
            "notas": {"voz": 7, "sin_humo": 3, "claridad": 8},
            "problemas": ["No consta en tus hechos: «lo hago yo»"],
            "producir_aunque_no_pase": producir_aunque_no_pase,
        },
    )
    monkeypatch.setattr(
        flujo,
        "cargar",
        lambda: SimpleNamespace(
            dias_caducidad_aprobacion=1, producir_aunque_no_pase=producir_aunque_no_pase
        ),
    )
    producidos: list[str] = []
    for paso in ("producir_carrusel", "producir_textos", "producir_guia", "pedir_aprobacion"):
        monkeypatch.setattr(flujo, paso, lambda *a, _p=paso, **k: producidos.append(_p))
    return reg, producidos


def test_si_el_guion_no_pasa_no_se_produce_nada_mas_ni_se_pide_aprobacion(monkeypatch):
    reg, producidos = _guion_suspenso(monkeypatch, producir_aunque_no_pase=False)
    assert _corrida() == "guion_no_paso"
    assert producidos == []  # ni carrusel, ni textos, ni guía, ni aprobación
    assert reg.devueltas == ["fabrica-2026-11-04"]
    assert reg.estados[-1] == ("archivada", True)
    [aviso] = reg.mensajes
    assert "no pasó el control" in aviso and "sin_humo 3" in aviso
    assert "No consta en tus hechos" in aviso and "PRODUCIR_AUNQUE_NO_PASE" in aviso


def test_con_producir_aunque_no_pase_se_produce_y_se_pregunta_como_antes(monkeypatch):
    _, producidos = _guion_suspenso(monkeypatch, producir_aunque_no_pase=True)
    monkeypatch.setattr(flujo, "producir_carrusel", lambda r: 1 / 0)  # corta el flujo tras empezar
    with pytest.raises(ZeroDivisionError):
        _corrida()
    assert producidos == []  # no se paró antes de llegar al carrusel


def test_cambiar_el_interruptor_con_la_corrida_a_medias_no_cambia_su_camino(monkeypatch):
    """El valor se registró dentro del paso del guion: si Paulo lo cambia en el panel mientras la corrida
    está a medias, al recuperarse sigue el mismo camino y los pasos ya guardados siguen coincidiendo."""
    _reg, producidos = _guion_suspenso(monkeypatch, producir_aunque_no_pase=False)
    monkeypatch.setattr(
        flujo,
        "cargar",
        lambda: SimpleNamespace(dias_caducidad_aprobacion=1, producir_aunque_no_pase=True),
    )
    assert _corrida() == "guion_no_paso"
    assert producidos == []
