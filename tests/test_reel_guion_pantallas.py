"""Reglas del guion para las escenas «captura», «terminal» y «cifra» y su revisión en servidor."""

import logging

import pytest

from fabrica.calidad.exigencia import ErrorCalidad
from fabrica.estaciones.reel import Elemento, Fuente, fuente_de, redactar_reel, revisar
from tests.guiones_reel import guion
from tests.test_reel_estacion import LLM

URL = "https://codeia.dev/blog/claude-code-nuevas-best-practices"


def _captura(url: str = URL, **mas):
    t = guion()
    t.escenas[3] = t.escenas[3].model_copy(
        update={"tipo": "captura", "titular": "", "nota": "", "url": url, **mas}
    )
    return t


def _terminal(linea: str = "$ claude --model opus"):
    t = guion()
    t.escenas[3] = t.escenas[3].model_copy(
        update={
            "tipo": "terminal",
            "nota": "",
            "elementos": [Elemento(texto=linea, cuando="avisar a")],
        }
    )
    return t


def test_fuente_de_detecta_la_url_y_el_codigo_del_articulo():
    assert fuente_de(None) == Fuente()
    assert fuente_de({"url": f" {URL} ", "texto": "Solo prosa."}) == Fuente(URL, False)
    assert fuente_de({"url": "", "texto": "Haz:\n```bash\nls\n```"}).codigo
    assert fuente_de({"texto": "Ejecuta\n$ claude doctor"}).codigo


def test_una_captura_de_la_url_de_la_fuente_es_valida():
    t = _captura(clic="Recuenta tus skills", marca="skills", momento="cambio de precio")
    assert revisar(t, fuente=Fuente(URL)) == []
    # Mayúsculas, «www.» y barra final no la hacen otra dirección.
    otra = URL.replace("https://codeia.dev", "HTTPS://www.CODEIA.dev") + "/"
    assert revisar(_captura(otra), fuente=Fuente(URL)) == []


def test_la_captura_exige_la_direccion_de_la_fuente_y_se_rechaza_si_no_la_hay():
    assert any(
        "la fuente" in p for p in revisar(_captura("https://otra.dev/x"), fuente=Fuente(URL))
    )
    assert any("no tiene dirección" in p for p in revisar(_captura(), fuente=Fuente()))
    assert any("http(s)" in p for p in revisar(_captura("codeia.dev/x"), fuente=Fuente(URL)))
    assert any("http(s)" in p for p in revisar(_captura("file:///etc/hosts"), fuente=Fuente(URL)))


def test_la_captura_limita_clic_marca_y_exige_que_el_momento_se_diga():
    largo = "x" * 61
    p = revisar(_captura(clic=largo, marca=largo), fuente=Fuente(URL))
    assert sum("pasa de 60" in x for x in p) == 2
    p = revisar(_captura(momento="palabras que no se dicen"), fuente=Fuente(URL))
    assert any("no aparece tal cual" in x for x in p)


def test_los_campos_de_captura_no_valen_en_otras_escenas():
    t = guion()
    t.escenas[3] = t.escenas[3].model_copy(update={"clic": "algo"})
    assert any("solo van en la captura" in p for p in revisar(t))


def test_la_terminal_limita_el_largo_de_cada_linea_y_admite_hasta_cinco():
    assert revisar(_terminal(), fuente=Fuente(codigo=True)) == []
    p = revisar(_terminal("$ " + "x" * 50), fuente=Fuente(codigo=True))
    assert any("pasa de 44 caracteres" in x for x in p)
    t = _terminal()
    t.escenas[3].elementos = [Elemento(texto="$ ls", cuando="avisar a")] * 6
    assert any("entre 1 y 5 elementos" in x for x in revisar(t))
    t.escenas[3].elementos = []
    assert any("entre 1 y 5 elementos" in x for x in revisar(t))


def test_como_mucho_una_lista_por_reel():
    t = guion()
    t.escenas[3] = t.escenas[1].model_copy()  # segunda lista
    t.escenas[3].texto = "Un caso real: avisar a tus clientes de un cambio de precio."
    p = revisar(t)
    assert any("2 escenas de «lista»" in x for x in p)
    assert not any("«lista»" in x for x in revisar(guion()))


def test_con_url_o_codigo_en_la_fuente_hace_falta_una_captura_o_una_terminal():
    assert any("dirección" in p for p in revisar(guion(), fuente=Fuente(URL)))
    assert any("código" in p for p in revisar(guion(), fuente=Fuente(codigo=True)))
    assert revisar(guion(), fuente=Fuente()) == []
    assert not any(
        "al menos una escena" in p for p in revisar(_terminal(), fuente=Fuente(codigo=True))
    )


def test_la_barra_solo_va_en_la_cifra():
    t = guion()
    t.escenas[3] = t.escenas[3].model_copy(update={"barra": 40})
    assert any("«barra» solo va en la cifra" in p for p in revisar(t))
    t = guion()
    t.escenas[6] = t.escenas[6].model_copy(update={"barra": 40, "titular": "40%"})
    assert not any("barra" in p for p in revisar(t))


def test_la_cifra_admite_cuatro_caracteres_como_mucho():
    t = guion()
    t.escenas[6] = t.escenas[6].model_copy(update={"titular": "12345"})
    assert any("el número grande" in p for p in revisar(t))


def test_el_prompt_ofrece_los_tipos_nuevos_y_el_reintento_lleva_los_motivos_de_la_fuente():
    articulo = {"url": URL, "texto": "Prosa del post."}
    llm = LLM(guion(), _captura(clic="Recuenta tus skills"))
    t = redactar_reel(llm, "m", "guion", ["a"], articulo=articulo)
    assert "- captura:" in llm.prompts[0] and "- terminal:" in llm.prompts[0]
    assert "dirección" in llm.prompts[1] and t.escenas[3].tipo == "captura"


def test_un_rechazo_se_registra_y_si_persiste_tumba_el_reel(caplog):
    articulo = {"url": URL, "texto": "Prosa."}
    llm = LLM(guion(), guion())  # la fuente tiene URL y el guion no enseña nada de ella
    with caplog.at_level(logging.WARNING, logger="fabrica.reel"), pytest.raises(ErrorCalidad):
        redactar_reel(llm, "m", "guion", ["a"], articulo=articulo)
    assert any("con problemas" in r.message and "dirección" in r.message for r in caplog.records)
    assert any("rechazado tras reintentar" in r.message for r in caplog.records)


# --- seguridad de la captura


@pytest.mark.parametrize(
    "url",
    [
        "http://localhost:8742/x",
        "http://127.0.0.1/x",
        "http://[::1]/x",
        "http://10.0.0.5/x",
        "http://192.168.1.2/x",
        "http://169.254.169.254/latest",
        "http://0.0.0.0/x",
    ],
)
def test_una_captura_a_una_red_local_o_privada_se_rechaza_y_se_registra(url, caplog):
    with caplog.at_level(logging.WARNING, logger="fabrica.reel"):
        p = revisar(_captura(url), fuente=Fuente(url, False))
    assert any("red privada" in x for x in p)
    assert "Captura rechazada" in caplog.text


def test_las_capturas_se_fijan_a_la_url_de_la_fuente_aunque_el_modelo_escriba_otra():
    from fabrica.estaciones.reel import _con_url_de_la_fuente

    t = _con_url_de_la_fuente(_captura(URL.upper().replace("HTTPS", "https")), Fuente(URL, False))
    assert [e.url for e in t.escenas if e.tipo == "captura"] == [URL]
    assert t.escenas[0].url == ""
