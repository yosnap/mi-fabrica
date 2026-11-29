from fabrica.settings import Settings


def test_valores_por_defecto():
    ajustes = Settings(_env_file=None)
    assert ajustes.zona_horaria == "Europe/Madrid"
    assert ajustes.dbos_sqlite_ruta.name == "dbos.sqlite"


def test_la_ruta_de_sqlite_se_configura_por_entorno(monkeypatch, tmp_path):
    monkeypatch.setenv("SQLITE_RUTA", str(tmp_path / "otra.sqlite"))
    assert Settings(_env_file=None).sqlite_ruta == tmp_path / "otra.sqlite"
    monkeypatch.delenv("SQLITE_RUTA")
    assert Settings(_env_file=None).sqlite_ruta.name == "fabrica.sqlite"


def test_las_miniaturas_ab_estan_apagadas_por_defecto():
    assert Settings().miniaturas_activas is False
