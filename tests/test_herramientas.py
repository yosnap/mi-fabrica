from fabrica.calidad import herramientas as mod
from fabrica.calidad.herramientas import RevisionHerramientas, Uso
from fabrica.ideas.catalogo import Herramienta, herramientas_propias

CATALOGO = """# Catálogo

## Comunidad CodeIA

- Comunidad CodeIA: comunidad en español

## Herramientas propias

Cada línea dice qué es la herramienta.

- CostGuard: mide el gasto de tokens de Claude Code
- Central: el CRM personal de Paulo
- Línea sin dos puntos
- Vacía:

## Otra sección

- Fuera: no es una herramienta
"""

HERRAMIENTAS = [
    Herramienta("CostGuard", "mide el gasto de tokens de Claude Code"),
    Herramienta("Central", "el CRM personal de Paulo"),
    Herramienta("Presupuestos de Central", "módulo de Central que prepara presupuestos"),
]


class LLMRevision:
    def __init__(self, usos: list[Uso]) -> None:
        self.usos, self.prompts = usos, []

    def estructurado(self, prompt, esquema, modelo, max_tokens=2048):
        assert esquema is RevisionHerramientas
        self.prompts.append(prompt)
        return RevisionHerramientas(usos=self.usos)


def test_lee_solo_la_seccion_de_herramientas_propias(tmp_path):
    ruta = tmp_path / "catalogo.md"
    ruta.write_text(CATALOGO, encoding="utf-8")
    assert herramientas_propias(ruta) == [
        Herramienta("CostGuard", "mide el gasto de tokens de Claude Code"),
        Herramienta("Central", "el CRM personal de Paulo"),
    ]
    assert herramientas_propias(tmp_path / "no-existe.md") == []


def test_el_catalogo_real_tiene_costguard_y_central():
    nombres = [h.nombre for h in herramientas_propias()]
    assert "CostGuard" in nombres and "Central" in nombres


def test_el_bloque_del_prompt_lista_las_herramientas_y_prohibe_otras():
    bloque = mod.bloque_prompt(HERRAMIENTAS)
    assert "- CostGuard: mide el gasto de tokens de Claude Code" in bloque
    assert "Claude Mods" in bloque and "se explica" in bloque
    assert mod.bloque_prompt([]) == ""


def test_sin_herramientas_nombradas_no_llama_al_modelo():
    llm = LLMRevision([])
    assert mod.revisar(llm, "m", "Un texto sobre agentes y prompts.", HERRAMIENTAS) == []
    assert llm.prompts == []


def test_los_mods_se_bloquean_en_codigo_sin_llamar_al_modelo():
    llm = LLMRevision([])
    for texto in ("Usa los mods de auditoría.", "Instala Claude Mods hoy."):
        assert mod.revisar(llm, "m", texto, HERRAMIENTAS) == [mod.SIN_MODS]
    assert llm.prompts == []
    assert mod.revisar(llm, "m", "Los modos de trabajo del agente.", HERRAMIENTAS) == []


def test_una_herramienta_nombrada_sin_explicar_o_con_funciones_inventadas_no_pasa():
    llm = LLMRevision(
        [Uso(herramienta="costguard", explicada=False, no_consta=["audita el gasto del equipo"])]
    )
    problemas = mod.revisar(llm, "m", "Mira tu gasto con COSTGUARD cada día.", HERRAMIENTAS)
    assert len(problemas) == 3  # poco visible, sin explicar y función inventada
    assert problemas[0].startswith("Explica qué es CostGuard")
    assert "audita el gasto del equipo" in problemas[1]
    assert "- CostGuard: mide el gasto" in llm.prompts[0] and "Central" not in llm.prompts[0]


def test_una_herramienta_bien_explicada_pasa_y_la_que_el_modelo_omite_no():
    llm = LLMRevision([Uso(herramienta="CostGuard", explicada=True)])
    texto = "CostGuard, que mide el gasto de tokens de Claude Code, y Central."
    problemas = mod.revisar(llm, "m", texto, HERRAMIENTAS)
    esperado = "Explica qué es Central en la misma pieza, con lo que dice el catálogo: "
    assert problemas == [esperado + "el CRM personal de Paulo"]


def test_el_modulo_de_central_no_cuenta_como_central_suelto():
    vistas = mod.nombradas("El módulo Presupuestos de Central hace PDF.", HERRAMIENTAS)
    assert [h.nombre for h in vistas] == ["Presupuestos de Central"]
    assert mod.nombradas("La parte centralizada.", HERRAMIENTAS) == []


def test_central_como_adjetivo_no_cuenta_como_la_herramienta():
    assert mod.nombradas("la idea central es simple", HERRAMIENTAS) == []
    assert mod.nombradas("El punto Central del flujo es Central.", HERRAMIENTAS)[0].nombre == (
        "Central"
    )
    vistas = mod.nombradas("el módulo presupuestos de Central", HERRAMIENTAS)
    assert [h.nombre for h in vistas] == ["Presupuestos de Central"]


def test_costguard_se_detecta_con_espacio_guion_o_en_minusculas():
    for texto in ("Usa Cost Guard.", "Usa cost-guard.", "Usa costguard.", "Usa COSTGUARD."):
        assert [h.nombre for h in mod.nombradas(texto, HERRAMIENTAS)] == ["CostGuard"]


def test_las_variantes_de_los_mods_tambien_se_bloquean():
    llm = LLMRevision([])
    for texto in ("Prueba ClaudeMods.", "Con Claude Mods va.", "Un mod de Claude.", "Los mods."):
        assert mod.revisar(llm, "m", texto, HERRAMIENTAS) == [mod.SIN_MODS], texto
    assert mod.revisar(llm, "m", "Cambia de modo y de modos.", HERRAMIENTAS) == []


def test_la_respuesta_del_modelo_se_empareja_por_el_principio_del_nombre():
    llm = LLMRevision([Uso(herramienta="Central (CRM)", explicada=True)])
    assert mod.revisar(llm, "m", "Central, el CRM personal de Paulo.", HERRAMIENTAS) == []


def test_el_bloque_pide_el_patron_con_esta_skill_y_el_nombre_visible():
    bloque = mod.bloque_prompt(HERRAMIENTAS)
    assert "con esta skill hacemos esto" in bloque
    assert "nunca en minúsculas" in bloque and "qué hace" in bloque


def test_poco_visibles_penaliza_el_nombre_en_minusculas():
    assert mod.poco_visibles("Con CostGuard hacemos esto.", HERRAMIENTAS) == []
    assert mod.poco_visibles("usa costguard para ahorrar", HERRAMIENTAS)
    assert mod.poco_visibles("sin herramientas aquí", HERRAMIENTAS) == []


def test_revisar_penaliza_herramienta_poco_visible_y_sin_explicar():
    llm = LLMRevision([Uso(herramienta="CostGuard", explicada=False)])
    problemas = mod.revisar(llm, "m", "mira costguard", HERRAMIENTAS)
    assert any("nombre propio tal cual" in p for p in problemas)
    assert any("Explica qué es CostGuard" in p for p in problemas)
    llm = LLMRevision([Uso(herramienta="CostGuard", explicada=True)])
    assert mod.revisar(llm, "m", "CostGuard mide tu gasto de tokens", HERRAMIENTAS) == []
