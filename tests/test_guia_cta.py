"""Llamada a la acción de la guía por red: Instagram pide comentar, el resto lleva el enlace."""

from datetime import date

import pytest

from fabrica.estado import repositorio as repo
from fabrica.guia import cta

RUN = "fabrica-prueba-2026-11-30-111111"
URL = "https://cdn.x/guia.pdf"
CUERPO = "Mira cómo montar tu agente.\n\n#ia #agentes"


def test_instagram_invita_a_comentar_y_no_lleva_enlace():
    texto = cta.con_cta("instagram", CUERPO)
    assert "coméntame GUÍA" in cta.resolver(texto, URL)
    assert URL not in cta.resolver(texto, URL)
    assert texto.rstrip().endswith("#ia #agentes")  # los hashtags siguen al final
    assert cta.MARCADOR_CTA not in cta.resolver(texto, URL)


@pytest.mark.parametrize("red", ["x", "facebook", "linkedin", "youtube", "tiktok"])
def test_el_resto_de_redes_lleva_el_enlace_en_la_descripcion(red):
    final = cta.resolver(cta.con_cta(red, "Mira esto."), URL)
    assert final.endswith(f"Guía con todo esto: {URL}")
    assert "GUÍA" not in final.replace("Guía", "")


@pytest.mark.parametrize("red", ["instagram", "x", "facebook", "linkedin", "youtube"])
def test_sin_url_la_linea_se_quita_limpia(red):
    final = cta.resolver(cta.con_cta(red, CUERPO), None)
    assert final == CUERPO
    assert "{" not in final and "guía" not in final.lower()


def test_con_cta_es_idempotente_y_respeta_el_limite_de_x():
    una = cta.con_cta("x", "palabra " * 60, 270)
    assert cta.con_cta("x", una, 270) == una
    assert len(cta.resolver(una, "https://cdn.x/" + "a" * 40)) <= 270


def test_vista_previa_antes_de_aprobar_avisa_y_despues_usa_la_url():
    texto = cta.con_cta("facebook", "Hola")
    assert cta.PENDIENTE in cta.vista_previa(texto, None)
    assert URL in cta.vista_previa(texto, {"url": URL})
    assert "guía" not in cta.vista_previa(texto, {"url": None}).lower()


def _enviar(run_id, formato):
    return cta.resolver_todos(
        repo.publicaciones_pendientes(run_id, formato), repo.guia_alojada(run_id)
    )


@pytest.fixture
def entrega():
    repo.crear_run(RUN, date(2026, 11, 30))
    repo.guardar_texto_publicacion(RUN, "instagram", "carrusel", CUERPO)
    repo.guardar_texto_publicacion(RUN, "x", "carrusel", "Gancho")
    repo.guardar_texto_publicacion(RUN, "youtube", "reel", "Título")


def test_anadir_cta_y_enviar_resuelve_con_la_url_guardada(entrega):
    cta.anadir_cta(RUN)
    cta.anadir_cta(RUN)  # repetir no duplica
    crudo = repo.publicaciones_pendientes(RUN, "carrusel")
    assert crudo["x"].count(cta.MARCADOR_ENLACE) == 1
    repo.guardar_guia_alojada(RUN, "bunny", url=URL)
    carrusel = _enviar(RUN, "carrusel")
    assert carrusel["x"].endswith(URL) and "coméntame GUÍA" in carrusel["instagram"]
    assert _enviar(RUN, "reel")["youtube"].endswith(URL)


def test_enviar_sin_url_no_deja_marcadores(entrega):
    cta.anadir_cta(RUN)
    repo.guardar_guia_alojada(RUN, "bunny", error="falta configuración")
    for formato in ("carrusel", "reel"):
        for texto in _enviar(RUN, formato).values():
            assert "{" not in texto and "guía" not in texto.lower()


def test_la_lista_de_publicaciones_del_panel_no_enseña_marcadores(entrega):
    from fabrica.panel import consultas

    cta.anadir_cta(RUN)
    perfil = repo.perfil_de_run_id(RUN)
    antes = consultas.publicaciones(perfil, None, 1)[0]
    assert antes and all("{" not in p["texto"] for p in antes)
    repo.guardar_guia_alojada(RUN, "bunny", url=URL)
    despues = {p["red"]: p["texto"] for p in consultas.publicaciones(perfil, None, 1)[0]}
    assert URL in despues["x"] and "{" not in despues["instagram"]
