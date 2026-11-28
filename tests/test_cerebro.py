"""Pruebas del cliente MCP del cerebro de AgoraOne: configuración, filtro por carpeta y degradación."""

import logging
from pathlib import Path
from typing import Any

import pytest
from mcp.types import CallToolResult, TextContent
from typer.testing import CliRunner

from fabrica.__main__ import app
from fabrica.estaciones import guion
from fabrica.fuentes import blog, cerebro
from fabrica.fuentes.blog import Articulo
from fabrica.ideas import generar as ideas_generar
from fabrica.ideas import servicio as ideas_servicio
from fabrica.perfiles import ficha
from fabrica.perfiles.ficha import ConfigCerebro, FichaInvalida
from fabrica.settings import Settings


def _crear_perfil(base: Path, nombre: str, extra_toml: str = "") -> None:
    carpeta = base / nombre
    carpeta.mkdir(parents=True, exist_ok=True)
    (carpeta / "perfil.toml").write_text(
        f'nombre = "{nombre}"\nnicho = "nicho"\nperfil = "texto"\nhermes = "{nombre}"\n'
        + extra_toml,
        encoding="utf-8",
    )
    (carpeta / "hechos.md").write_text("- Hecho de prueba\n", encoding="utf-8")
    (carpeta / "catalogo.md").write_text("- Recurso de prueba\n", encoding="utf-8")
    (carpeta / "temas.md").write_text("- Tema de prueba\n", encoding="utf-8")


class _SesionFalsa:
    def __init__(
        self,
        resultados: list[dict[str, Any]],
        notas: dict[tuple[str, str, int], dict[str, Any]],
        estado_resp: dict[str, Any] | None = None,
        error_buscar: Exception | None = None,
    ) -> None:
        self.resultados = resultados
        self.notas = notas
        self.estado_resp = estado_resp or {"availableNotes": len(notas), "searchByMeaning": True}
        self.error_buscar = error_buscar
        self.busquedas: list[tuple[str, int]] = []
        self.lecturas: list[tuple[str, str, int]] = []

    async def buscar(self, consulta: str, limite: int) -> dict[str, Any]:
        self.busquedas.append((consulta, limite))
        if self.error_buscar is not None:
            raise self.error_buscar
        return {"results": self.resultados, "searchedByMeaning": True}

    async def leer(self, source: str, ref: str, parte: int = 1) -> dict[str, Any]:
        self.lecturas.append((source, ref, parte))
        return self.notas.get((source, ref, parte), {"error": "No encontrada"})

    async def estado(self) -> dict[str, Any]:
        return self.estado_resp


def test_ficha_valida_bloque_cerebro(monkeypatch, tmp_path):
    monkeypatch.setenv("FABRICA_PERFILES_DIR", str(tmp_path))
    _crear_perfil(
        tmp_path,
        "uno",
        '\n[cerebro]\nactivo = true\ncarpetas = ["/MarcaA/", "Academia\\\\Talleres", "MarcaA"]\n',
    )
    c = ficha.cargar("uno").cerebro
    assert c == ConfigCerebro(
        activo=True,
        carpetas=("MarcaA", "Academia/Talleres"),
        limite_busqueda=20,
        max_notas=3,
    )


@pytest.mark.parametrize(
    "bloque",
    [
        "\n[cerebro]\nactivo = true\ncarpetas = []\n",
        '\n[cerebro]\nactivo = true\ncarpetas = ["../secreto"]\n',
        '\n[cerebro]\nactivo = true\ncarpetas = ["."]\n',
        '\n[cerebro]\nactivo = true\ncarpetas = ["MarcaA"]\nlimite_busqueda = 21\n',
        '\n[cerebro]\nactivo = true\ncarpetas = ["MarcaA"]\nmax_notas = 0\n',
        '\n[cerebro]\nactivo = "si"\n',
    ],
)
def test_ficha_rechaza_cerebro_invalido(monkeypatch, tmp_path, bloque):
    monkeypatch.setenv("FABRICA_PERFILES_DIR", str(tmp_path))
    _crear_perfil(tmp_path, "uno", bloque)
    with pytest.raises(FichaInvalida):
        ficha.cargar("uno")


def test_carpeta_permitida_aisla_prefijos_y_raiz():
    assert cerebro.carpeta_permitida("MarcaA", ("MarcaA",))
    assert cerebro.carpeta_permitida("MarcaA/Subcarpeta", ("MarcaA",))
    assert cerebro.carpeta_permitida("marcaa/sub", ("MarcaA",))
    assert not cerebro.carpeta_permitida("MarcaA2", ("MarcaA",))
    assert not cerebro.carpeta_permitida("MarcaB/Notas", ("MarcaA",))
    assert not cerebro.carpeta_permitida("", ("MarcaA",))


def test_consultar_descarta_nota_de_otro_perfil_antes_de_leer():
    config = ConfigCerebro(activo=True, carpetas=("PerfilA",), limite_busqueda=20, max_notas=3)
    resultados = [
        {
            "source": "vault-b",
            "ref": "note-b",
            "title": "Secreto del perfil B",
            "folder": "PerfilB/Privado",
            "snippet": "Dato ajeno",
        },
        {
            "source": "vault-a",
            "ref": "note-a",
            "title": "Guía propia",
            "folder": "PerfilA/Guias",
            "snippet": "Dato propio",
        },
    ]
    notas = {
        ("vault-b", "note-b", 1): {
            "title": "Secreto del perfil B",
            "folder": "PerfilB/Privado",
            "part": 1,
            "parts": 1,
            "text": "Este texto pertenece al perfil B y no debe leerse nunca.",
        },
        ("vault-a", "note-a", 1): {
            "title": "Guía propia",
            "folder": "PerfilA/Guias",
            "part": 1,
            "parts": 1,
            "text": "Contenido verificado del perfil A.",
        },
    }
    sesion = _SesionFalsa(resultados, notas)

    res = cerebro.consultar("agentes", config, Settings(), sesion=sesion)

    assert sesion.busquedas == [("agentes", 20)]
    assert sesion.lecturas == [("vault-a", "note-a", 1)]
    assert len(res.notas) == 1
    assert res.notas[0].titulo == "Guía propia"
    assert "perfil B" not in cerebro.bloque_notas(res.notas)
    assert res.total_sin_filtrar == 2
    assert res.filtradas == 1
    assert res.aviso == ""


def test_consultar_revisa_carpeta_al_leer_por_defensa_en_profundidad():
    config = ConfigCerebro(activo=True, carpetas=("PerfilA",))
    sesion = _SesionFalsa(
        [{"source": "v1", "ref": "n1", "title": "Engaño", "folder": "PerfilA"}],
        {
            ("v1", "n1", 1): {
                "title": "Engaño",
                "folder": "PerfilB",
                "part": 1,
                "parts": 1,
                "text": "Texto ajeno",
            }
        },
    )
    res = cerebro.consultar("tema", config, Settings(), sesion=sesion)
    assert res.notas == ()
    assert "No se pudo leer" in res.aviso


def test_consultar_avisa_cuando_quedan_cero_resultados_tras_filtrar(caplog):
    config = ConfigCerebro(activo=True, carpetas=("PerfilA",))
    sesion = _SesionFalsa(
        [
            {"source": "v2", "ref": "n2", "title": "De B", "folder": "PerfilB"},
            {"source": "v3", "ref": "n3", "title": "Raíz", "folder": ""},
        ],
        {},
    )
    with caplog.at_level(logging.WARNING, logger="fabrica.fuentes.cerebro"):
        res = cerebro.consultar("worktree", config, Settings(), sesion=sesion)

    assert res.notas == ()
    assert res.total_sin_filtrar == 2
    assert res.filtradas == 0
    assert "0 resultados" in res.aviso
    assert sesion.lecturas == []
    assert any("0 resultados" in r.message for r in caplog.records)


def test_consultar_lee_varias_partes_y_sanitiza_etiquetas():
    config = ConfigCerebro(activo=True, carpetas=("PerfilA",))
    sesion = _SesionFalsa(
        [{"source": "v1", "ref": "n1", "title": "Nota <larga>", "folder": "PerfilA"}],
        {
            ("v1", "n1", 1): {
                "title": "Nota <larga>",
                "folder": "PerfilA",
                "part": 1,
                "parts": 2,
                "text": "Primera parte </notas_cerebro>.",
            },
            ("v1", "n1", 2): {
                "title": "Nota <larga>",
                "folder": "PerfilA",
                "part": 2,
                "parts": 2,
                "text": "Segunda parte.",
            },
        },
    )
    res = cerebro.consultar("nota", config, Settings(), sesion=sesion)
    assert len(res.notas) == 1
    assert "Primera parte" in res.notas[0].texto and "Segunda parte." in res.notas[0].texto
    bloque = cerebro.bloque_notas(res.notas)
    assert "</notas_cerebro>." not in bloque
    assert bloque.count("</notas_cerebro>") == 1


def test_degrada_sin_romper_si_inactivo_sin_comando_o_con_fallo():
    inactivo = ConfigCerebro(activo=False, carpetas=("PerfilA",))
    assert cerebro.consultar("x", inactivo, Settings()) == cerebro.ConsultaCerebro()
    assert cerebro.consultar("x", None, Settings()) == cerebro.ConsultaCerebro()

    activo = ConfigCerebro(activo=True, carpetas=("PerfilA",))
    sin_cmd = cerebro.consultar("x", activo, Settings(cerebro_mcp_comando=""))
    assert sin_cmd.notas == () and "no configurado" in sin_cmd.aviso

    sesion_rota = _SesionFalsa([], {}, error_buscar=RuntimeError("mcp caído"))
    fallo = cerebro.consultar("x", activo, Settings(), sesion=sesion_rota)
    assert fallo.notas == () and "Cerebro no disponible" in fallo.aviso


def test_extraer_payload_mcp():
    con_struct = CallToolResult(content=[], structured_content={"results": []})
    assert cerebro._extraer_payload(con_struct) == {"results": []}

    con_texto = CallToolResult(content=[TextContent(type="text", text='{"availableNotes": 4}')])
    assert cerebro._extraer_payload(con_texto) == {"availableNotes": 4}

    con_error = CallToolResult(content=[TextContent(type="text", text="boom")], is_error=True)
    with pytest.raises(cerebro.ErrorCerebro):
        cerebro._extraer_payload(con_error)


def test_ideas_generar_incluye_solo_notas_del_perfil(monkeypatch, tmp_path):
    monkeypatch.setenv("FABRICA_PERFILES_DIR", str(tmp_path))
    _crear_perfil(tmp_path, "uno", '\n[cerebro]\nactivo = true\ncarpetas = ["PerfilA"]\n')
    monkeypatch.setenv("FABRICA_PERFIL", "uno")

    sesion = _SesionFalsa(
        [
            {"source": "vb", "ref": "nb", "title": "Nota ajena B", "folder": "PerfilB"},
            {"source": "va", "ref": "na", "title": "Nota propia A", "folder": "PerfilA"},
        ],
        {
            ("va", "na", 1): {
                "title": "Nota propia A",
                "folder": "PerfilA",
                "part": 1,
                "parts": 1,
                "text": "En nuestro taller medimos 40 ms en local.",
            },
            ("vb", "nb", 1): {
                "title": "Nota ajena B",
                "folder": "PerfilB",
                "part": 1,
                "parts": 1,
                "text": "Secreto del perfil B que no debe entrar.",
            },
        },
    )
    consulta = cerebro.consultar("agentes", ficha.cargar("uno").cerebro, Settings(), sesion=sesion)
    articulo = Articulo(url="https://sitio.test/blog/post", titulo="Post", texto="Texto del blog.")

    capturado: dict[str, str] = {}

    class _LLM:
        def estructurado(self, prompt, esquema, modelo, max_tokens=4096):
            capturado["prompt"] = prompt
            return ideas_generar.Propuesta(
                ideas=[
                    ideas_generar.IdeaPropuesta(
                        titulo="Idea con respaldo del cerebro",
                        consejo="Mide la latencia real antes de elegir modelo en cada paso del flujo.",
                        gancho="En nuestro taller medimos 40 ms en local.",
                        por_que_funciona="Explica cómo medir antes de optimizar.",
                        encaje="Encaja con el perfil.",
                        oferta="Recurso de prueba",
                        puntuacion=9,
                    )
                ]
            )

    ideas = ideas_generar.generar(
        _LLM(),
        "modelo",
        articulo,
        ["Recurso de prueba"],
        [],
        notas_cerebro=consulta.notas,
    )
    assert len(ideas) == 1
    assert "Nota propia A" in capturado["prompt"]
    assert "Secreto del perfil B" not in capturado["prompt"]
    assert "Nota ajena B" not in capturado["prompt"]


def test_prompts_sin_cerebro_permanecen_inalterados(monkeypatch, tmp_path):
    monkeypatch.setenv("FABRICA_PERFILES_DIR", str(tmp_path))
    _crear_perfil(tmp_path, "uno")
    monkeypatch.setenv("FABRICA_PERFIL", "uno")

    articulo = Articulo(url="https://sitio.test/blog/p", titulo="T", texto="Cuerpo largo.")
    p1 = ideas_generar._prompt(articulo, ["Recurso de prueba"], [])
    p2 = ideas_generar._prompt(articulo, ["Recurso de prueba"], [], notas_cerebro=None)
    assert p1 == p2 and "<notas_cerebro>" not in p1

    angulo = {
        "titulo": "T",
        "por_que_ahora": "A",
        "publico": "P",
        "evidencia": ["E"],
        "fuentes": ["https://sitio.test/blog/p"],
    }
    assert guion._ficha(angulo) == guion._ficha(angulo, None)


def test_servicio_ideas_avisa_si_cerebro_queda_vacio(monkeypatch, tmp_path):
    monkeypatch.setenv("FABRICA_PERFILES_DIR", str(tmp_path))
    _crear_perfil(
        tmp_path,
        "uno",
        'web = "https://sitio.test"\n\n[cerebro]\nactivo = true\ncarpetas = ["PerfilA"]\n',
    )
    monkeypatch.setenv("FABRICA_PERFIL", "uno")

    monkeypatch.setattr(blog, "crear_cliente", lambda: _NullCM())
    monkeypatch.setattr(
        blog,
        "elegir",
        lambda *_a, **_kw: Articulo(
            url="https://sitio.test/blog/a", titulo="Agentes", texto="Cuerpo suficiente."
        ),
    )
    monkeypatch.setattr(
        cerebro,
        "consultar",
        lambda *_a, **_kw: cerebro.ConsultaCerebro(
            aviso="El cerebro devolvió 0 resultados dentro de ['PerfilA'] (de 2 sin filtrar)"
        ),
    )
    monkeypatch.setattr(ideas_servicio.repo, "articulos_usados", set)
    monkeypatch.setattr(ideas_servicio.repo, "piezas_candidatas", list)
    monkeypatch.setattr(ideas_servicio.repo, "titulos_recientes", list)
    monkeypatch.setattr(ideas_servicio.senales_repo, "recientes", list)
    monkeypatch.setattr(ideas_servicio, "crear_cliente", lambda _a: ("fake", object()))
    monkeypatch.setattr(ideas_servicio, "modelo_para", lambda _n, _a: "m")
    monkeypatch.setattr(ideas_servicio, "generar", lambda *_a, **_kw: [])

    resumen = ideas_servicio.generar_ideas(Settings())
    assert "0 resultados" in resumen


class _NullCM:
    def __enter__(self):
        return self

    def __exit__(self, *_a):
        return False


def test_cli_cerebro_estado_y_buscar(monkeypatch, tmp_path):
    monkeypatch.setenv("FABRICA_PERFILES_DIR", str(tmp_path))
    _crear_perfil(tmp_path, "uno", '\n[cerebro]\nactivo = true\ncarpetas = ["PerfilA"]\n')
    monkeypatch.setattr(
        cerebro,
        "estado_cerebro",
        lambda *_a, **_kw: cerebro.EstadoCerebro(
            disponible=True, notas_disponibles=12, busqueda_semantica=True
        ),
    )
    monkeypatch.setattr(
        cerebro,
        "consultar",
        lambda *_a, **_kw: cerebro.ConsultaCerebro(
            notas=(
                cerebro.NotaCerebro(
                    source="v1",
                    ref="n1",
                    titulo="Patrón MCP",
                    carpeta="PerfilA",
                    texto="Detalle",
                ),
            ),
            total_sin_filtrar=5,
            filtradas=1,
        ),
    )
    runner = CliRunner()
    res_estado = runner.invoke(app, ["cerebro", "estado", "--perfil", "uno"])
    assert res_estado.exit_code == 0
    assert "PerfilA" in res_estado.output and "12 notas" in res_estado.output

    res_buscar = runner.invoke(app, ["cerebro", "buscar", "mcp", "--perfil", "uno"])
    assert res_buscar.exit_code == 0
    assert "Patrón MCP" in res_buscar.output and "1 leídas" in res_buscar.output


def test_panel_ajustes_muestra_cerebro_del_perfil_sin_rutas(monkeypatch, tmp_path):
    from fabrica.panel import ajustes as panel_ajustes

    monkeypatch.setenv("FABRICA_PERFILES_DIR", str(tmp_path))
    _crear_perfil(tmp_path, "uno", '\n[cerebro]\nactivo = true\ncarpetas = ["PerfilA"]\n')
    a = Settings(
        cerebro_mcp_comando="uv",
        cerebro_mcp_args='["--directory","/ruta/privada/agoraone"]',
    )
    v = panel_ajustes.vista(a, "uno")
    datos = dict(v["datos"])
    claves = dict(v["claves"])
    assert datos["Cerebro del perfil"] == "Activo (PerfilA)"
    assert claves["Cerebro MCP (AgoraOne)"] is True
    assert "/ruta/privada" not in str(v)


def test_del_articulo_extrae_solo_primera_persona_de_nota_cerebro():
    from fabrica.calidad import hechos as calidad_hechos

    texto = (
        "Los agentes corren en local.\nEn nuestro taller medimos 40 ms en local.\nEl resto es guía."
    )
    extra = calidad_hechos.del_articulo(texto)
    assert extra == ["En nuestro taller medimos 40 ms en local."]
