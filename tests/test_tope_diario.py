"""Tope de gasto diario por perfil: ficha, comprobación antes de cada llamada y reintentos."""

from decimal import Decimal

import pytest

from fabrica.llm import consumo
from fabrica.llm.clientes import ClienteAnthropic
from fabrica.llm.consumo import TopeDiarioSuperado, atribuir, comprobar_tope, no_reintentar_tope
from fabrica.perfiles import ficha

FICHA = 'nombre = "N"\nhermes = "h"\nnicho = "n"\nperfil = "p"\n'


@pytest.fixture
def perfiles(tmp_path, monkeypatch):
    monkeypatch.setenv("FABRICA_PERFILES_DIR", str(tmp_path))
    monkeypatch.setenv("FABRICA_PERFIL", "uno")

    def crear(nombre: str, extra: str = "") -> None:
        (tmp_path / nombre).mkdir(exist_ok=True)
        (tmp_path / nombre / "perfil.toml").write_text(FICHA + extra, encoding="utf-8")

    return crear


@pytest.fixture
def gasto(monkeypatch):
    """Gasto de hoy por perfil; apunta los perfiles consultados."""
    datos: dict[str, Decimal] = {}
    consultados: list[str] = []

    def coste(dia, zona, perfil=None):
        consultados.append(perfil)
        return datos.get(perfil, Decimal(0))

    monkeypatch.setattr("fabrica.estado.repositorio.coste_del_dia", coste)
    datos["_consultados"] = consultados  # type: ignore[assignment]
    return datos


def test_sin_tope_no_bloquea_ni_consulta_la_base(perfiles, gasto):
    perfiles("uno")
    gasto["uno"] = Decimal(999)
    comprobar_tope()
    assert gasto["_consultados"] == []


def test_por_debajo_del_tope_deja_pasar(perfiles, gasto):
    perfiles("uno", "tope_diario_usd = 5\n")
    gasto["uno"] = Decimal("4.99")
    comprobar_tope()


def test_al_llegar_al_tope_bloquea_y_no_llama_al_modelo(perfiles, gasto):
    perfiles("uno", "tope_diario_usd = 5.0\n")
    gasto["uno"] = Decimal(5)
    llamadas = []
    cliente = ClienteAnthropic("anthropic", "k", "http://x")
    cliente._c = type(
        "C", (), {"messages": type("M", (), {"create": lambda *a, **k: llamadas.append(1)})}
    )()
    with pytest.raises(TopeDiarioSuperado) as e:
        cliente.texto("hola", "claude-sonnet-5-5")
    assert (e.value.perfil, e.value.gastado, e.value.tope) == ("uno", Decimal(5), Decimal("5.0"))
    assert "tope diario" in str(e.value)
    assert llamadas == []


def test_el_tope_de_un_perfil_no_afecta_a_otro(perfiles, gasto):
    perfiles("uno", "tope_diario_usd = 1\n")
    perfiles("dos")
    gasto["uno"] = Decimal(10)
    gasto["dos"] = Decimal(10)
    with atribuir("fabrica-dos-2026-11-26", "guion"):
        comprobar_tope()  # la corrida es de «dos», sin tope aunque el activo sea «uno»
    with atribuir("fabrica-uno-2026-11-26", "guion"), pytest.raises(TopeDiarioSuperado):
        comprobar_tope()
    assert gasto["_consultados"] == ["uno"]


def test_si_falla_la_medida_del_gasto_se_deja_pasar(perfiles, monkeypatch):
    perfiles("uno", "tope_diario_usd = 1\n")

    def roto(*a, **k):
        raise RuntimeError("sin base")

    monkeypatch.setattr("fabrica.estado.repositorio.coste_del_dia", roto)
    comprobar_tope()


def test_el_tope_no_se_reintenta():
    assert not no_reintentar_tope(TopeDiarioSuperado("uno", Decimal(2), Decimal(1)))
    assert no_reintentar_tope(RuntimeError("otro"))


def test_la_ficha_lee_el_tope(perfiles):
    perfiles("uno", "tope_diario_usd = 2.5\n")
    perfiles("dos")
    assert ficha.cargar("uno").tope_diario_usd == Decimal("2.5")
    assert ficha.cargar("dos").tope_diario_usd is None


@pytest.mark.parametrize("valor", ["0", "-1", '"5"', "true", "[1]", "nan", "inf"])
def test_ficha_con_tope_invalido_se_rechaza(perfiles, valor):
    perfiles("uno", f"tope_diario_usd = {valor}\n")
    with pytest.raises(ficha.FichaInvalida):
        ficha.cargar("uno")


def test_el_modulo_documenta_el_tope():
    assert "tope_diario_usd" in (consumo.__doc__ or "")
