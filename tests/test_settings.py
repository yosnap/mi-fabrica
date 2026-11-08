from fabrica.settings import Settings


def test_valores_por_defecto():
    ajustes = Settings(_env_file=None)
    assert ajustes.zona_horaria == "Europe/Madrid"
    assert ajustes.database_url == ""


def test_la_conexion_a_la_base_de_datos_se_reintenta_si_falla(monkeypatch):
    import psycopg

    from fabrica.estado import repositorio

    llamadas = []

    class Falsa:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def conectar(url, **kw):
        llamadas.append(url)
        if len(llamadas) < 3:
            raise psycopg.OperationalError("conexión cortada")
        return Falsa()

    monkeypatch.setattr(repositorio.psycopg, "connect", conectar)
    monkeypatch.setattr(repositorio.time, "sleep", lambda s: None)
    monkeypatch.setattr(
        repositorio, "cargar", lambda: type("A", (), {"database_url": "postgres://x"})()
    )
    with repositorio.conexion():
        pass
    assert len(llamadas) == 3


def test_las_miniaturas_ab_estan_apagadas_por_defecto():
    assert Settings().miniaturas_activas is False
