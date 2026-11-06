import pytest

from fabrica.video_largo.skill import ErrorSkill, lanzar


def _skill(tmp_path, codigo):
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts" / "directo.py").write_text(codigo)
    return tmp_path


def test_lanza_el_paso_sin_app_y_devuelve_la_salida(tmp_path):
    skill = _skill(
        tmp_path,
        "import os, sys\nprint(os.environ['FC_SIN_APP'], *sys.argv[1:])\n",
    )
    assert lanzar(skill, "silencios", "--dir", "/x").split() == ["1", "silencios", "--dir", "/x"]


def test_un_fallo_se_convierte_en_error_con_el_mensaje(tmp_path):
    skill = _skill(tmp_path, "import sys\nsys.exit('no hay estado')\n")
    with pytest.raises(ErrorSkill, match="silencios.*no hay estado"):
        lanzar(skill, "silencios")


def test_falta_la_skill(tmp_path):
    with pytest.raises(ErrorSkill, match="No encuentro la skill"):
        lanzar(tmp_path, "silencios")
