from fabrica.settings import Settings


def test_valores_por_defecto():
    ajustes = Settings(_env_file=None)
    assert ajustes.zona_horaria == "Europe/Madrid"
    assert ajustes.database_url == ""
