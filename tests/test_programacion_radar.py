"""Programación semanal del radar: una por perfil con bot y radar activo."""

from types import SimpleNamespace

import pytest

from fabrica.orquestacion import programacion

BASE = 'nombre="X"\nhermes="x"\nnicho="n"\nperfil="p"\n'
RADAR = (
    '[radar]\nactivo = {activo}\ncriterios = "c"\ncategorias = ["a"]\ntope_corrida_usd = 1\n{extra}'
)


class Prog:
    def __init__(self, monkeypatch, con_bot, existentes=()):
        self.entradas: list[dict] = []
        self.quitadas: list[str] = []
        monkeypatch.setattr(programacion.DBOS, "apply_schedules", self.entradas.extend)
        monkeypatch.setattr(programacion.DBOS, "delete_schedule", self.quitadas.append)
        monkeypatch.setattr(
            programacion.DBOS,
            "list_schedules",
            lambda **k: [SimpleNamespace(schedule_name=n) for n in existentes],
            raising=False,
        )
        monkeypatch.setattr(programacion, "perfiles_con_bot", lambda: list(con_bot))


@pytest.fixture
def crear(tmp_path, monkeypatch):
    monkeypatch.setenv("FABRICA_PERFILES_DIR", str(tmp_path))

    def hacer(nombre: str, radar: str = "") -> None:
        (tmp_path / nombre).mkdir(exist_ok=True)
        (tmp_path / nombre / "perfil.toml").write_text(BASE + radar, encoding="utf-8")

    return hacer


def test_solo_los_perfiles_con_bot_y_radar_activo_se_programan(crear, monkeypatch):
    crear("ana", RADAR.format(activo="true", extra=""))
    crear("beto", RADAR.format(activo="false", extra=""))
    crear("cris")
    crear("sin-bot", RADAR.format(activo="true", extra=""))
    prog = Prog(monkeypatch, ["ana", "beto", "cris"])
    programacion.aplicar_radar()
    assert {e["schedule_name"]: e["context"] for e in prog.entradas} == {"radar-semanal-ana": "ana"}
    assert set(prog.quitadas) == {
        "radar-semanal-beto",
        "radar-semanal-cris",
        "radar-semanal-sin-bot",
    }


def test_sin_cron_propio_es_domingo_a_las_ocho_de_la_tarde_en_madrid(crear, monkeypatch):
    crear("ana", RADAR.format(activo="true", extra=""))
    prog = Prog(monkeypatch, ["ana"])
    programacion.aplicar_radar()
    (entrada,) = prog.entradas
    assert entrada["schedule"] == "0 20 * * 0"
    assert entrada["cron_timezone"] == "Europe/Madrid"
    assert entrada["workflow_fn"] is programacion.radar_semanal
    assert entrada["automatic_backfill"] is False


def test_con_cron_propio_se_usa_ese(crear, monkeypatch):
    crear("ana", RADAR.format(activo="true", extra='cron = "30 8 * * 1"\n'))
    prog = Prog(monkeypatch, ["ana"])
    programacion.aplicar_radar()
    assert prog.entradas[0]["schedule"] == "30 8 * * 1"


def test_se_borran_las_programaciones_de_perfiles_que_ya_no_estan(crear, monkeypatch):
    crear("ana", RADAR.format(activo="true", extra=""))
    prog = Prog(monkeypatch, ["ana"], existentes=["radar-semanal-ana", "radar-semanal-borrado"])
    programacion.aplicar_radar()
    assert prog.quitadas == ["radar-semanal-borrado"]


def test_una_ficha_invalida_conserva_la_programacion_existente_avisa_y_no_frena_a_las_demas(
    crear, monkeypatch
):
    crear("ana", RADAR.format(activo="true", extra=""))
    crear("mala", "[radar]\nactivo = true\n")
    prog = Prog(monkeypatch, ["mala", "ana"], existentes=["radar-semanal-mala"])
    avisos: list[str] = []
    monkeypatch.setattr(
        programacion,
        "bot_para_avisos",
        lambda perfil: SimpleNamespace(enviar_texto=avisos.append),
    )
    programacion.aplicar_radar()
    assert [e["schedule_name"] for e in prog.entradas] == ["radar-semanal-ana"]
    assert prog.quitadas == []
    assert len(avisos) == 1 and "mala" in avisos[0]


def test_el_fallo_de_un_perfil_no_frena_a_los_demas_y_se_avisa(crear, monkeypatch):
    crear("ana", RADAR.format(activo="true", extra=""))
    crear("beto", RADAR.format(activo="true", extra=""))
    Prog(monkeypatch, ["ana", "beto"])
    aplicadas: list[str] = []

    def aplicar(entradas):
        for e in entradas:
            if e["schedule_name"] == "radar-semanal-ana":
                raise ConnectionError("base caída")
            aplicadas.append(e["schedule_name"])

    monkeypatch.setattr(programacion.DBOS, "apply_schedules", aplicar)
    with pytest.raises(RuntimeError, match="ana"):
        programacion.aplicar_radar()
    assert aplicadas == ["radar-semanal-beto"]


def test_el_arranque_aplica_el_radar_y_un_fallo_suyo_no_lo_tumba(monkeypatch):
    monkeypatch.setattr(programacion.DBOS, "register_queue", lambda *a, **k: None)
    monkeypatch.setattr(programacion.DBOS, "apply_schedules", lambda e: None)
    monkeypatch.setattr(programacion, "aplicar_nocturna", lambda: None)

    def roto():
        raise RuntimeError("fallo")

    monkeypatch.setattr(programacion, "aplicar_radar", roto)
    programacion.aplicar_programacion()  # no lanza


def test_un_fallo_al_enviar_el_resumen_no_repite_la_corrida(monkeypatch):
    from fabrica.orquestacion import radar as flujo

    corridas: list[str] = []
    monkeypatch.setattr(flujo, "correr_radar", lambda perfil: corridas.append(perfil) or "texto")
    intentos: list[str] = []

    def enviar(perfil, texto):
        intentos.append(texto)
        if len(intentos) == 1:
            raise ConnectionError("telegram caído")
        return True

    monkeypatch.setattr(flujo, "enviar_resumen", enviar)
    texto = flujo.radar_correr_paso("ana")
    with pytest.raises(ConnectionError):
        flujo.radar_enviar_paso("ana", texto)
    # DBOS reintenta solo el paso de envío, con el texto ya guardado del paso de la corrida.
    assert flujo.radar_enviar_paso("ana", texto) is True
    assert corridas == ["ana"] and intentos == ["texto", "texto"]
