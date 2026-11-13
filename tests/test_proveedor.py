import pytest

from fabrica.settings import Settings, proveedor_activo


def _ajustes(**kw) -> Settings:
    return Settings(_env_file=None, **kw)


def test_por_defecto_usa_el_sdk_de_claude_sin_clave():
    nombre, clave, url = proveedor_activo(_ajustes(anthropic_api_key="a"))
    assert (nombre, clave, url) == ("claude_sdk", "", "")


def test_anthropic_con_su_clave_y_url():
    nombre, clave, url = proveedor_activo(
        _ajustes(llm_proveedor="anthropic", anthropic_api_key="a")
    )
    assert (nombre, clave, url) == ("anthropic", "a", "https://api.anthropic.com")


def test_elige_openrouter_con_su_clave_y_url():
    nombre, clave, url = proveedor_activo(
        _ajustes(llm_proveedor="openrouter", openrouter_api_key="o", anthropic_api_key="a")
    )
    assert (nombre, clave, url) == ("openrouter", "o", "https://openrouter.ai/api")


def test_proveedor_desconocido_falla():
    with pytest.raises(ValueError):
        proveedor_activo(_ajustes(llm_proveedor="otro"))


def test_variables_vacias_se_ignoran():
    nombre, _, url = proveedor_activo(
        _ajustes(llm_proveedor="anthropic", anthropic_base_url="", openrouter_base_url="")
    )
    assert (nombre, url) == ("anthropic", "https://api.anthropic.com")
    assert proveedor_activo(_ajustes(llm_proveedor=""))[0] == "claude_sdk"
