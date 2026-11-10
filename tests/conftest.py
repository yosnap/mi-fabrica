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
