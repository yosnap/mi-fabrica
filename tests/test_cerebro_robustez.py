"""Pruebas de robustez del cliente del cerebro: guion, timeout real, respuestas malformadas y rutas."""

import json
import sys
import time

import pytest

from fabrica.fuentes import cerebro
from fabrica.orquestacion import flujo
from fabrica.perfiles.ficha import ConfigCerebro
from fabrica.settings import Settings
from tests.test_cerebro import _SesionFalsa

CONFIG = ConfigCerebro(activo=True, carpetas=("PerfilA",), limite_busqueda=20, max_notas=3)


@pytest.mark.parametrize(
    "carpeta",
    ["PerfilA/../PerfilB", "PerfilA/..", ".", "..", "", "/", "PerfilA/./x/.."],
)
def test_carpeta_permitida_rechaza_rutas_peligrosas(carpeta):
    assert not cerebro.carpeta_permitida(carpeta, ("PerfilA",))


@pytest.mark.parametrize(
    ("carpeta", "esperado"),
    [("/PerfilA/", True), ("PerfilA\\sub", True), ("PerfilA//x", True), ("PerfilAx", False)],
)
def test_carpeta_permitida_normaliza_barras(carpeta, esperado):
    assert cerebro.carpeta_permitida(carpeta, ("PerfilA",)) is esperado


def test_carpeta_base_invalida_no_permite_nada():
    assert not cerebro.carpeta_permitida("PerfilA", ("..", "."))


def _nota(ref: str, **extra) -> dict:
    return {
        "title": f"Nota {ref}",
        "folder": "PerfilA/Notas",
        "part": 1,
        "parts": 1,
        "text": f"Texto de {ref}.",
        **extra,
    }


def test_nota_malformada_no_descarta_las_demas():
    resultados = [
        {"source": "v", "ref": "mala", "folder": "PerfilA/Notas"},
        {"source": "v", "ref": "buena", "folder": "PerfilA/Notas"},
    ]
    notas = {
        ("v", "mala", 1): _nota("mala", parts="muchas"),
        ("v", "buena", 1): _nota("buena"),
    }
    res = cerebro.consultar("x", CONFIG, Settings(), sesion=_SesionFalsa(resultados, notas))
    assert {n.ref for n in res.notas} == {"mala", "buena"}
    assert next(n for n in res.notas if n.ref == "mala").texto == "Texto de mala."


def test_resultados_mal_formados_se_ignoran():
    resultados = [
        "basura",
        {"source": 1, "ref": "x", "folder": "PerfilA"},
        {"source": "v", "ref": "ok", "folder": "PerfilA/Notas"},
    ]
    notas = {("v", "ok", 1): _nota("ok")}
    res = cerebro.consultar("x", CONFIG, Settings(), sesion=_SesionFalsa(resultados, notas))
    assert [n.ref for n in res.notas] == ["ok"]


def test_results_no_lista_degrada_con_aviso():
    class Sesion(_SesionFalsa):
        async def buscar(self, consulta, limite):
            return {"results": "no es lista"}

    res = cerebro.consultar("x", CONFIG, Settings(), sesion=Sesion([], {}))
    assert res.notas == () and "Cerebro no disponible" in res.aviso


def test_aviso_no_filtra_detalle_de_excepciones_ajenas():
    sesion = _SesionFalsa([], {}, error_buscar=FileNotFoundError("/ruta/privada/mcp"))
    res = cerebro.consultar("x", CONFIG, Settings(), sesion=sesion)
    assert "/ruta/privada" not in res.aviso and "Cerebro no disponible" in res.aviso


def test_bloque_notas_escapa_comillas_y_ampersand_en_atributos():
    nota = cerebro.NotaCerebro(
        source="v", ref="r", titulo='Hola" falso="1 & <b>', carpeta="PerfilA", texto="cuerpo"
    )
    bloque = cerebro.bloque_notas([nota])
    assert 'titulo="Hola&quot; falso=&quot;1 &amp; b"' in bloque


def test_timeout_real_con_servidor_colgado():
    ajustes = Settings(
        cerebro_mcp_comando=sys.executable,
        cerebro_mcp_args=json.dumps(["-c", "import time; time.sleep(60)"]),
        cerebro_mcp_timeout_s=1,
    )
    inicio = time.monotonic()
    res = cerebro.consultar("x", CONFIG, ajustes)
    assert res.notas == () and "Cerebro no disponible" in res.aviso
    assert time.monotonic() - inicio < 15


class _Parado(Exception):
    pass


def test_escribir_guion_usa_solo_primera_persona_de_notas_permitidas(monkeypatch):
    resultados = [
        {"source": "v", "ref": "a", "folder": "PerfilA/Notas"},
        {"source": "v", "ref": "b", "folder": "PerfilB/Ajena"},
    ]
    notas = {
        ("v", "a", 1): _nota(
            "a", text="Dato general de la nota.\nEn nuestro taller medimos 40 ms."
        ),
        ("v", "b", 1): _nota("b", folder="PerfilB/Ajena", text="En mi casa secreta pasó algo."),
    }
    sesion = _SesionFalsa(resultados, notas)
    consulta = cerebro.consultar("tema", CONFIG, Settings(), sesion=sesion)
    capturado: dict = {}

    def falso_producir(*_a, hechos=None, notas_cerebro=None, **_kw):
        capturado["hechos"] = hechos
        capturado["notas"] = notas_cerebro
        raise _Parado

    class Ficha:
        cerebro = CONFIG

    monkeypatch.setattr(flujo, "cargar", lambda: Settings())
    monkeypatch.setattr(flujo.ficha, "cargar", lambda *_a, **_k: Ficha())
    monkeypatch.setattr(flujo.cerebro, "consultar", lambda *_a, **_k: consulta)
    monkeypatch.setattr(flujo, "crear_cliente", lambda _a: ("fake", object()))
    monkeypatch.setattr(flujo, "modelo_para", lambda _n, _a: "m")
    monkeypatch.setattr(flujo.repo, "motivos_de_rechazo", list)
    monkeypatch.setattr(flujo, "atribuir", lambda *_a, **_k: __import__("contextlib").nullcontext())
    monkeypatch.setattr(flujo, "producir_guion", falso_producir)

    with pytest.raises(_Parado):
        flujo.escribir_guion("run", {"titulo": "Tema", "articulo": None})

    assert "En nuestro taller medimos 40 ms." in capturado["hechos"]
    assert not any("Dato general" in h or "casa secreta" in h for h in capturado["hechos"])
    assert [n.ref for n in capturado["notas"]] == ["a"]
