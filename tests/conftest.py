from pathlib import Path

"""Ajustes comunes: los tests nunca leen ni escriben los ficheros reales del panel de Paulo."""

import pytest


@pytest.fixture(autouse=True)
def _ficheros_del_panel_aislados(tmp_path, monkeypatch):
    from fabrica import settings
    from fabrica.panel import acceso

    monkeypatch.setattr(settings, "FICHERO_AJUSTES", tmp_path / "panel-ajustes.json")
    monkeypatch.setattr(acceso, "FICHERO_ACCESO", tmp_path / "panel-acceso.json")
    # Los tests de las páginas no inician sesión; los del acceso lo piden de forma explícita.
    monkeypatch.setattr(acceso, "EXIGIR_POR_DEFECTO", False)


@pytest.fixture(autouse=True)
def _consumo_sin_base_de_datos(request, monkeypatch):
    """Las llamadas a modelos fuera de una corrida también se anotan: en los tests nunca llegan a la
    base de datos real. Un test que quiera ver lo registrado sustituye esta función por la suya.
    Los de integración trabajan contra la base a propósito y guardan el consumo de verdad."""
    if "integracion" in request.node.path.parts:
        return
    monkeypatch.setattr("fabrica.estado.repositorio.guardar_consumo", lambda *a, **k: None)


@pytest.fixture(autouse=True)
def _ficha_de_prueba(tmp_path_factory, monkeypatch):
    """Los tests no dependen de la ficha real del perfil: usan una ficha mínima propia."""
    from fabrica import perfil

    raiz = tmp_path_factory.mktemp("perfiles")
    d = raiz / "prueba"
    d.mkdir()
    (d / "perfil.toml").write_text(
        'nombre = "Prueba"\nhermes = "prueba"\nnicho = "nicho de prueba"\nperfil = "perfil de prueba"\n',
        encoding="utf-8",
    )
    for nombre in ("hechos.md", "temas.md"):
        (d / nombre).write_text("- dato de prueba\n", encoding="utf-8")
    # Algunas estaciones distinguen herramientas propias: se usa el catálogo de ejemplo del repo.
    catalogo = Path(__file__).parents[1] / "docs" / "catalogo-codeia.md"
    (d / "catalogo.md").write_text(catalogo.read_text(encoding="utf-8"), encoding="utf-8")
    hermes = tmp_path_factory.mktemp("hermes")
    (hermes / "profiles" / "prueba").mkdir(parents=True)
    (hermes / "profiles" / "prueba" / "SOUL.md").write_text("voz de prueba", encoding="utf-8")
    monkeypatch.setenv("FABRICA_HERMES_DIR", str(hermes))
    monkeypatch.setenv("FABRICA_PERFILES_DIR", str(raiz))
    monkeypatch.setenv("FABRICA_PERFIL", "prueba")
    perfil._ficha.cache_clear()
    yield
    perfil._ficha.cache_clear()


@pytest.fixture(autouse=True)
def _integracion_sin_servicio_en_marcha(request):
    """Los de integración comparten base de datos y cola de DBOS con `fabrica servir`: con el servicio
    en marcha, el proceso de los tests puede coger una corrida real y ejecutarla con código de prueba."""
    if "integracion" not in request.node.path.parts:
        return
    import subprocess

    if (
        subprocess.run(
            ["pgrep", "-f", "fabrica servir"], check=False, capture_output=True
        ).returncode
        == 0
    ):
        pytest.fail("Para `fabrica servir` antes de pasar los tests de integración.")
