from types import SimpleNamespace

import pytest

from fabrica.orquestacion import programacion


def test_la_cola_escalona_las_corridas_en_vez_de_lanzarlas_a_la_vez(monkeypatch):
    registros: list[tuple] = []
    monkeypatch.setattr(
        programacion.DBOS, "register_queue", lambda *a, **k: registros.append((a, k))
    )
    monkeypatch.setattr(programacion.DBOS, "apply_schedules", lambda entradas: None)
    programacion.aplicar_programacion()
    (nombre,), kw = registros[0]
    assert nombre == programacion.COLA
    assert kw["limiter"] == {"limit": 1, "period": programacion.ESPACIO_ENTRE_CORRIDAS_S}


def test_programa_tambien_la_busqueda_de_videos_largos_con_una_cola_de_uno_en_uno(monkeypatch):
    colas: list[tuple] = []
    entradas: list[dict] = []
    monkeypatch.setattr(programacion.DBOS, "register_queue", lambda *a, **k: colas.append((a, k)))
    monkeypatch.setattr(programacion.DBOS, "apply_schedules", entradas.extend)
    programacion.aplicar_programacion()
    assert (("video-largo",), {"concurrency": 1}) in colas
    # Los shorts esperan aprobación días: su cola no limita la concurrencia.
    assert (("shorts-aprobacion",), {}) in colas
    busqueda = next(e for e in entradas if e["schedule_name"] == "fabrica-video-largo")
    assert busqueda["schedule"] == "30 2 * * *"


class _Programacion:
    """Sustituye DBOS y los perfiles con bot, y apunta lo programado y lo quitado."""

    def __init__(self, monkeypatch, con_bot, existentes=()):
        self.entradas: list[dict] = []
        self.quitadas: list[str] = []
        monkeypatch.setattr(programacion.DBOS, "register_queue", lambda *a, **k: None)
        monkeypatch.setattr(programacion.DBOS, "apply_schedules", self.entradas.extend)
        monkeypatch.setattr(programacion.DBOS, "delete_schedule", self.quitadas.append)
        monkeypatch.setattr(
            programacion.DBOS,
            "list_schedules",
            lambda **k: [SimpleNamespace(schedule_name=n) for n in existentes],
            raising=False,
        )
        monkeypatch.setattr(programacion, "perfiles_con_bot", lambda: list(con_bot))

    def nocturnas(self) -> set[str]:
        return {e["schedule_name"] for e in self.entradas if "nocturna" in e["schedule_name"]}


def test_la_corrida_nocturna_esta_en_pausa_por_defecto_y_se_quita_la_guardada(monkeypatch):
    monkeypatch.delenv("CORRIDA_NOCTURNA_ACTIVA", raising=False)
    prog = _Programacion(monkeypatch, ["prueba"])
    programacion.aplicar_programacion()
    assert {e["schedule_name"] for e in prog.entradas} == {
        "fabrica-video-largo",
        "fabrica-vigilancia",
        "fabrica-descubrimiento",
    }
    assert prog.quitadas == [
        "fabrica-nocturna",
        "fabrica-nocturna-prueba",
        "radar-semanal-prueba",
    ]


def test_activada_la_corrida_nocturna_se_programa_y_no_se_quita(monkeypatch):
    monkeypatch.setenv("CORRIDA_NOCTURNA_ACTIVA", "true")
    prog = _Programacion(monkeypatch, ["prueba"])
    programacion.aplicar_programacion()
    assert {e["schedule_name"] for e in prog.entradas} == {
        "fabrica-nocturna-prueba",
        "fabrica-video-largo",
        "fabrica-vigilancia",
        "fabrica-descubrimiento",
    }
    assert prog.quitadas == ["fabrica-nocturna", "radar-semanal-prueba"]


def _preparar_perfiles(monkeypatch, nombres):
    from fabrica.perfiles import ficha

    for n in nombres:
        carpeta = ficha.base() / n
        carpeta.mkdir(exist_ok=True)
        (carpeta / "perfil.toml").write_text('nombre="X"\nhermes="x"\nnicho="n"\nperfil="p"\n')
    monkeypatch.setenv("CORRIDA_NOCTURNA_ACTIVA", "true")


def test_cada_perfil_con_bot_tiene_su_programacion_con_su_perfil_como_contexto(monkeypatch):
    _preparar_perfiles(monkeypatch, ["ana", "beto"])
    prog = _Programacion(monkeypatch, ["ana", "beto", "prueba"])
    programacion.aplicar_nocturna()
    assert {e["schedule_name"]: e["context"] for e in prog.entradas} == {
        "fabrica-nocturna-ana": "ana",
        "fabrica-nocturna-beto": "beto",
        "fabrica-nocturna-prueba": "prueba",
    }


def test_un_perfil_sin_bot_no_se_programa_aunque_no_tenga_servicio_de_publicacion(monkeypatch):
    _preparar_perfiles(monkeypatch, ["ana", "sin-bot"])
    prog = _Programacion(monkeypatch, ["ana"], existentes=["fabrica-nocturna-sin-bot"])
    programacion.aplicar_nocturna()
    assert prog.nocturnas() == {"fabrica-nocturna-ana"}
    assert "fabrica-nocturna-sin-bot" in prog.quitadas
    assert "fabrica-nocturna-ana" not in prog.quitadas


def test_se_borran_las_programaciones_de_perfiles_que_ya_no_existen(monkeypatch):
    _preparar_perfiles(monkeypatch, ["ana"])
    prog = _Programacion(
        monkeypatch, ["ana"], existentes=["fabrica-nocturna-ana", "fabrica-nocturna-borrado"]
    )
    programacion.aplicar_nocturna()
    assert "fabrica-nocturna-borrado" in prog.quitadas
    assert prog.nocturnas() == {"fabrica-nocturna-ana"}


def test_con_la_nocturna_apagada_se_quitan_tambien_las_huerfanas(monkeypatch):
    _preparar_perfiles(monkeypatch, ["ana"])
    monkeypatch.setenv("CORRIDA_NOCTURNA_ACTIVA", "false")
    prog = _Programacion(monkeypatch, ["ana"], existentes=["fabrica-nocturna-borrado"])
    programacion.aplicar_nocturna()
    assert prog.entradas == []
    assert {"fabrica-nocturna-ana", "fabrica-nocturna-borrado"} <= set(prog.quitadas)


def test_el_fallo_de_un_perfil_no_frena_a_los_demas(monkeypatch):
    _preparar_perfiles(monkeypatch, ["ana", "beto"])
    prog = _Programacion(monkeypatch, ["ana", "beto", "prueba"])
    aplicadas: list[str] = []

    def aplicar(entradas):
        for e in entradas:
            if e["schedule_name"] == "fabrica-nocturna-ana":
                raise ConnectionError("base caída")
            aplicadas.append(e["schedule_name"])

    monkeypatch.setattr(programacion.DBOS, "apply_schedules", aplicar)
    with pytest.raises(RuntimeError, match="ana"):
        programacion.aplicar_nocturna()
    assert aplicadas == ["fabrica-nocturna-beto", "fabrica-nocturna-prueba"]
    assert prog.quitadas[0] == "fabrica-nocturna"


def test_el_disparador_encola_cada_perfil_con_su_run_id_y_no_se_pisan(monkeypatch):
    from datetime import UTC, datetime

    encoladas: list[tuple] = []
    monkeypatch.setattr(
        programacion.DBOS, "enqueue_workflow", lambda cola, fn, *a: encoladas.append((cola, a))
    )
    hora = datetime(2026, 11, 28, 0, 0, tzinfo=UTC)
    programacion.disparador.__wrapped__(hora, "ana")
    programacion.disparador.__wrapped__(hora, "beto")
    assert encoladas == [
        ("fabrica", ("fabrica-ana-2026-11-28", "2026-11-28")),
        ("fabrica", ("fabrica-beto-2026-11-28", "2026-11-28")),
    ]


def test_la_corrida_en_curso_manda_sobre_el_perfil_global():
    from fabrica.orquestacion.eventos import perfil_de_run_id
    from fabrica.perfiles import ficha

    assert ficha.activo() == "prueba"
    with ficha.en_perfil(perfil_de_run_id("fabrica-ana-2026-11-28")):
        assert ficha.activo() == "ana"
    assert ficha.activo() == "prueba"
