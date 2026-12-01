import pytest

from fabrica.calidad.exigencia import ErrorCalidad
from fabrica.estaciones.reel import TextoReel, posicion, redactar_reel, revisar, texto_hablado
from tests.guiones_reel import TITULO, guion, guion_con_interfaz


class LLM:
    def __init__(self, *respuestas):
        self.prompts, self.respuestas = [], list(respuestas)

    def estructurado(self, prompt, esquema, modelo, max_tokens=2048):
        self.prompts.append(prompt)
        return self.respuestas.pop(0)


def _corto():
    t = guion()
    t.escenas[1].texto = "Un agente investiga, escribe y renombra."
    t.escenas[
        2
    ].texto = "¿La puedo verificar? Si puedes, delega. ¿La puedo deshacer? Si no, supervisa."
    t.escenas[4].texto = "Uno. Saca la lista. Dos. Redacta. Tres. Monta el envío."
    t.escenas[4].nota = ""
    return t


def test_revisar_acepta_un_guion_correcto():
    assert revisar(guion()) == []


def test_revisar_detecta_la_longitud_y_la_falta_de_invitacion():
    t = _corto()
    t.escenas[-1].texto = "Gracias por llegar hasta aquí."
    problemas = revisar(t)
    assert any("entre 130 y 175" in p for p in problemas)
    assert any("codeia.dev" in p for p in problemas)


def test_revisar_exige_tres_ganchos_y_titulo_entre_ellos():
    t = guion()
    t.ganchos = ["uno", "dos"]
    assert any("3 ganchos" in p for p in revisar(t))
    t.ganchos = ["uno", "dos", "tres"]
    assert any("3 ganchos" in p for p in revisar(t))


def test_revisar_exige_gancho_al_principio_y_cierre_al_final():
    t = guion()
    t.escenas[0].texto = "Otra frase distinta del título."
    assert any("título, copiado tal cual" in p for p in revisar(t))
    t = guion()
    t.escenas[-1].tipo = "titular"
    t.escenas[-1].titular = "Fin"
    assert any("«cierre»" in p for p in revisar(t))


def test_revisar_exige_el_caso_practico_por_pasos():
    t = guion()
    for e in t.escenas:
        if e.tipo == "pasos":
            e.tipo, e.elementos, e.titular, e.sello = "titular", [], "Un caso", ""
    assert any("caso práctico" in p for p in revisar(t))


def test_revisar_exige_que_cada_elemento_aparezca_con_palabras_del_texto():
    t = guion()
    t.escenas[1].elementos[0].cuando = "Analiza"
    assert any("«Analiza» no aparece" in p for p in revisar(t))


def test_revisar_rechaza_textos_de_pantalla_demasiado_largos_y_listas_fuera_de_rango():
    t = guion()
    t.escenas[1].elementos[
        0
    ].texto = "Investiga un tema durante horas y te trae un informe completo"
    t.escenas[1].elementos = t.escenas[1].elementos[:1]
    problemas = revisar(t)
    assert any("pasa de 48 caracteres" in p for p in problemas)
    assert any("entre 2 y 4 elementos" in p for p in problemas)


def test_revisar_exige_un_titulo_de_3_a_10_palabras():
    corto = guion()
    corto.titulo = "Agentes"
    assert any("título" in p for p in revisar(corto))


def test_posicion_ignora_signos_y_mayusculas_y_respeta_el_orden():
    texto = "¿La puedo verificar? Si puedes, delega. ¿La puedo deshacer?"
    assert posicion("la puedo", texto) == 0
    assert posicion("¿La puedo", texto, 1) == 6
    assert posicion("supervisa", texto) is None


def test_texto_hablado_une_las_escenas():
    assert texto_hablado(guion()).startswith(TITULO + " Un agente es una IA")


def test_reintenta_una_vez_con_los_motivos():
    llm = LLM(_corto(), guion())
    t = redactar_reel(llm, "m", "guion", ["a", "b", "c", "d"])
    assert len(t.escenas) == 8 and len(llm.prompts) == 2
    assert "entre 130 y 175" in llm.prompts[1]


def test_si_sigue_mal_tras_el_reintento_falla():
    llm = LLM(_corto(), _corto())
    with pytest.raises(ErrorCalidad):
        redactar_reel(llm, "m", "guion", ["a", "b", "c", "d"])
    assert len(llm.prompts) == 2


def test_el_prompt_pide_ganchos_ritmo_hablado_y_caso_practico_por_escenas():
    llm = LLM(guion())
    redactar_reel(llm, "m", "guion", ["a", "b", "c", "d"])
    p = llm.prompts[0]
    assert "tres distintos" in p and "Ritmo para la voz" in p
    assert "caso práctico" in p and "Tipos de escena" in p


def test_revisar_rechaza_palabras_que_la_voz_separaria():
    t = guion()
    t.escenas[-1].texto = t.escenas[-1].texto.replace("codeia.dev y", "codeia.dev—y")
    assert any("codeia.dev solo" in p or "la voz separa" in p for p in revisar(t))


def test_tras_el_reintento_se_recorta_lo_que_sobra_y_no_tumba_el_reel_un_cuando_sin_encontrar():
    regular = guion()
    regular.escenas[1].elementos[0].cuando = "Analiza"  # no está en el texto: se repartirá
    regular.escenas[4].elementos.append(regular.escenas[4].elementos[0].model_copy())  # 4 pasos
    llm = LLM(_corto(), regular)
    t = redactar_reel(llm, "m", "guion", ["a"])
    assert len(t.escenas[4].elementos) == 3 and t.escenas[1].elementos[0].cuando == "Analiza"


def test_una_escena_del_caso_practico_puede_llevar_un_solo_paso():
    t = guion()
    t.escenas[5].elementos = t.escenas[5].elementos[:1]
    assert revisar(t) == []


def test_el_primer_intento_exige_que_cada_elemento_tenga_sus_palabras():
    regular = guion()
    regular.escenas[1].elementos[0].cuando = "Analiza"
    llm = LLM(regular, guion())
    redactar_reel(llm, "m", "guion", ["a"])
    assert len(llm.prompts) == 2 and "Analiza" in llm.prompts[1]


def test_con_consejo_el_prompt_del_reel_parte_de_el():
    llm = LLM(guion())
    consejo = "Pide al agente el test que falla antes del código y no toques nada hasta verlo"
    redactar_reel(llm, "m", "guion", ["a"], consejo=consejo)
    p = llm.prompts[0]
    assert f"<consejo>\n{consejo}\n</consejo>" in p
    assert "Sin saludos a mitad del vídeo" in p and "UN paso concreto para probarlo hoy" in p
    assert "tres o cuatro ejemplos concretos" not in p
    assert "entre 130 y 175" not in p and "Entre 130 y 175 palabras" in p


def test_sin_consejo_el_reel_elige_una_idea_del_carrusel_como_antes():
    llm = LLM(guion())
    redactar_reel(llm, "m", "guion", ["a"])
    assert "UNA sola idea del carrusel" in llm.prompts[0] and "<consejo>" not in llm.prompts[0]


def test_el_reel_que_nombra_los_mods_no_pasa():
    t = guion()
    t.escenas[1].texto += " Lo vigilan los Claude Mods."
    with pytest.raises(ErrorCalidad, match="Claude Mods"):
        redactar_reel(LLM(t, t), "m", "guion", ["a"])


def test_con_un_consejo_sobre_algo_que_no_se_descarga_no_se_pide_probarlo_hoy():
    llm = LLM(guion())
    consejo = "Guarda tus presupuestos en Central y pídeselos a Claude por MCP cuando los necesites"
    redactar_reel(llm, "m", "guion", ["a"], consejo=consejo)
    p = llm.prompts[0]
    assert "probarlo hoy" not in p
    assert "sin pedirle que instale ni descargue Central" in p


def test_un_guion_guardado_antes_de_los_campos_nuevos_sigue_validando():
    datos = guion().model_dump()
    for campo in ("publico", "herramienta"):
        datos.pop(campo)
    for e in datos["escenas"]:
        for campo in ("ui", "para_ti", "no_para_ti"):
            e.pop(campo)
    t = TextoReel.model_validate(datos)
    assert t.publico == "" and t.herramienta == "" and t.escenas[-1].para_ti == []
    # El guion viejo no tiene filtro en el cierre: solo se exige a los guiones nuevos.
    assert any("para_ti" in p for p in revisar(t))


def test_revisar_acepta_la_interfaz_y_la_herramienta_destacada():
    assert revisar(guion_con_interfaz("terminal")) == []


def test_revisar_pide_filas_a_la_interfaz_y_el_filtro_del_cierre():
    t = guion_con_interfaz()
    t.escenas[3].elementos = t.escenas[3].elementos[:1]
    t.escenas[-1].no_para_ti = []
    problemas = revisar(t)
    assert any("Escena 4 (interfaz): lleva entre 2 y 4" in p for p in problemas)
    assert any("«no_para_ti» lleva entre 1 y 3" in p for p in problemas)


def test_la_herramienta_destacada_necesita_una_escena_de_interfaz_y_decirse_en_voz():
    t = guion()
    t.herramienta = "Skill inexistente"
    problemas = revisar(t)
    assert any("«interfaz»" in p for p in problemas)
    assert any("Skill inexistente" in p and "texto hablado" in p for p in problemas)


def test_el_publico_lo_pone_el_perfil_y_no_el_modelo(monkeypatch):
    from fabrica import perfil

    monkeypatch.setattr(perfil, "PUBLICO", "PARA QUIEN PROGRAMA CON CLAUDE", raising=False)
    inventado = guion()
    inventado.publico = "Para todo el mundo"
    llm = LLM(inventado)
    t = redactar_reel(llm, "m", "guion", ["d1"], hechos=None, modelo_revision="m")
    assert t.publico == "PARA QUIEN PROGRAMA CON CLAUDE"
