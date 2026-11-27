"""El perfil que se guarda en cada escritura sale del run_id, no del entorno (con dobles de conexión)."""

from datetime import date
from decimal import Decimal

import pytest

from fabrica.estado import repositorio as repo
from fabrica.estado.repositorio import (
    guardar_consumo as guardar_consumo_real,  # el conftest lo anula
)


class ConexionDoble:
    def __init__(self):
        self.llamadas: list[tuple[str, tuple]] = []

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, sql, params=()):
        self.llamadas.append((sql, params))
        return self

    def fetchone(self):
        return (Decimal("1.5"),)


@pytest.fixture
def con(monkeypatch):
    doble = ConexionDoble()
    monkeypatch.setattr(repo, "conexion", lambda **k: doble)
    monkeypatch.setenv("FABRICA_PERFIL", "entorno")
    return doble


def test_crear_run_guarda_el_perfil_del_run_id(con):
    repo.crear_run("fabrica-otro-2026-11-03", date(2026, 11, 3))
    assert con.llamadas[0][1][-1] == "otro"


def test_crear_run_antiguo_es_de_codeia(con):
    repo.crear_run("fabrica-2026-11-03", date(2026, 11, 3))
    assert con.llamadas[0][1][-1] == "codeia"


def test_guardar_texto_publicacion_guarda_el_perfil_del_run_id(con):
    repo.guardar_texto_publicacion("fabrica-otro-2026-11-03", "x", "carrusel", "t")
    assert con.llamadas[0][1][-1] == "otro"


def test_guardar_consumo_guarda_el_perfil_del_run_id(con):
    guardar_consumo_real("fabrica-otro-2026-11-03", "guion", "m", 1, 1, Decimal("0.1"))
    assert con.llamadas[0][1][-1] == "otro"


def test_guardar_consumo_sin_corrida_usa_el_perfil_activo(con):
    guardar_consumo_real(None, "guion", "m", 1, 1, None)
    assert con.llamadas[0][1][-1] == "entorno"


def test_coste_del_dia_filtra_por_perfil(con):
    assert repo.coste_del_dia(date(2026, 11, 3), "Europe/Madrid") == Decimal("1.5")
    sql, params = con.llamadas[0]
    assert "perfil = %s" in sql and params[-1] == "entorno"
    repo.coste_del_dia(date(2026, 11, 3), "Europe/Madrid", "otro")
    assert con.llamadas[1][1][-1] == "otro"
