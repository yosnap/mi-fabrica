from datetime import date

import pytest

from fabrica.orquestacion.eventos import (
    carpeta_de_corrida,
    mensaje_aprobacion,
    perfil_de_run_id,
    run_id_para,
)
from fabrica.perfiles.ficha import FichaInvalida


def test_run_id_por_perfil_y_noche():
    assert run_id_para("codeia", date(2026, 11, 3)) == "fabrica-codeia-2026-11-03"


def test_run_id_con_sufijo():
    assert run_id_para("codeia", date(2026, 11, 3), "b") == "fabrica-codeia-2026-11-03-b"


def test_dos_perfiles_el_mismo_dia_no_comparten_run_id():
    dia = date(2026, 11, 3)
    assert run_id_para("codeia", dia) != run_id_para("otro", dia)


def test_run_id_rechaza_un_perfil_no_valido():
    with pytest.raises(FichaInvalida):
        run_id_para("../x", date(2026, 11, 3))


def test_artefactos_nuevos_van_bajo_el_perfil_activo(tmp_path, monkeypatch):
    monkeypatch.setenv("FABRICA_PERFIL", "uno")
    uno = carpeta_de_corrida(tmp_path, "fabrica-uno-2026-11-03")
    monkeypatch.setenv("FABRICA_PERFIL", "dos")
    dos = carpeta_de_corrida(tmp_path, "fabrica-dos-2026-11-03")
    assert uno == tmp_path / "uno" / "fabrica-uno-2026-11-03"
    assert dos == tmp_path / "dos" / "fabrica-dos-2026-11-03"
    assert uno != dos


def test_una_corrida_antigua_sigue_usando_su_carpeta_si_existe(tmp_path, monkeypatch):
    monkeypatch.setenv("FABRICA_PERFIL", "uno")
    antigua = tmp_path / "fabrica-2026-11-03"
    (antigua / "reel").mkdir(parents=True)
    (antigua / "reel" / "voz.mp3").write_bytes(b"voz")
    assert carpeta_de_corrida(tmp_path, "fabrica-2026-11-03") == antigua
    # Sin carpeta antigua, un id antiguo va a la de codeia, no a la del perfil del entorno.
    assert carpeta_de_corrida(tmp_path, "fabrica-2026-11-04") == (
        tmp_path / "codeia" / "fabrica-2026-11-04"
    )


def test_limpiar_actua_sobre_la_carpeta_antigua(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from fabrica.orquestacion import flujo

    antigua = tmp_path / "fabrica-2026-11-03"
    (antigua / "carrusel").mkdir(parents=True)
    (antigua / "carrusel" / "slide-01.png").write_bytes(b"x")
    monkeypatch.setattr(flujo, "cargar", lambda: SimpleNamespace(artefactos_dir=tmp_path))
    flujo._limpiar(SimpleNamespace(artefactos_dir=tmp_path), "fabrica-2026-11-03", "carrusel")
    assert not (antigua / "carrusel").exists()


@pytest.mark.parametrize(
    ("run_id", "perfil"),
    [
        ("fabrica-uno-2026-11-03", "uno"),
        ("fabrica-uno-dos-2026-11-03-235959", "uno-dos"),
        ("fabrica-" + "x" * 32 + "-2026-11-03-235959", "x" * 32),
        ("fabrica-2026-11-03", "codeia"),
        ("fabrica-2026-11-03-235959", "codeia"),
        ("short-abc-1", "codeia"),
    ],
)
def test_el_perfil_sale_del_run_id(run_id, perfil):
    assert perfil_de_run_id(run_id) == perfil


def test_mensaje_de_aprobacion_incluye_origen():
    m = mensaje_aprobacion("aprobado", "Paulo", "telegram")
    assert m["decision"] == "aprobado" and m["por"] == "Paulo" and m["canal"] == "telegram"


def test_decision_desconocida_se_rechaza():
    with pytest.raises(ValueError):
        mensaje_aprobacion("quizas", "Paulo", "cli")
