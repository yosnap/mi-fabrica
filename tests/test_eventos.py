from datetime import date
from pathlib import Path

import pytest

from fabrica.orquestacion.eventos import carpeta_de_corrida, mensaje_aprobacion, run_id_para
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


def test_la_ruta_guardada_es_relativa_a_artefactos_y_la_antigua_sigue_valiendo(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("FABRICA_PERFIL", "uno")
    nueva = carpeta_de_corrida(tmp_path, "r") / "reel" / "reel.mp4"
    assert nueva.relative_to(tmp_path) == Path("uno/r/reel/reel.mp4")
    antigua = tmp_path / "fabrica-2026-11-03" / "reel" / "reel.mp4"
    assert tmp_path / antigua.relative_to(tmp_path) == antigua


def test_mensaje_de_aprobacion_incluye_origen():
    m = mensaje_aprobacion("aprobado", "Paulo", "telegram")
    assert m["decision"] == "aprobado" and m["por"] == "Paulo" and m["canal"] == "telegram"


def test_decision_desconocida_se_rechaza():
    with pytest.raises(ValueError):
        mensaje_aprobacion("quizas", "Paulo", "cli")
