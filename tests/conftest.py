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
