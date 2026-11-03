from datetime import date

import pytest

from fabrica.orquestacion.eventos import mensaje_aprobacion, run_id_para


def test_run_id_por_noche():
    assert run_id_para(date(2026, 11, 3)) == "fabrica-2026-11-03"


def test_run_id_con_sufijo():
    assert run_id_para(date(2026, 11, 3), "b") == "fabrica-2026-11-03-b"


def test_mensaje_de_aprobacion_incluye_origen():
    m = mensaje_aprobacion("aprobado", "Paulo", "telegram")
    assert m["decision"] == "aprobado" and m["por"] == "Paulo" and m["canal"] == "telegram"


def test_decision_desconocida_se_rechaza():
    with pytest.raises(ValueError):
        mensaje_aprobacion("quizas", "Paulo", "cli")
