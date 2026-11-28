import json
import stat

import pytest
from fastapi.testclient import TestClient

from fabrica.panel import acceso as modulo
from fabrica.panel.acceso import Acceso, ClaveInvalida, Limitador, guardar_clave
from fabrica.panel.app import crear_app
from fabrica.panel.competidores import Operaciones
from fabrica.panel.portada import Portada
from fabrica.settings import Settings

CLAVE = "una-contraseña-larga-12"


@pytest.fixture
def fichero(tmp_path):
    f = tmp_path / "acceso.json"
    guardar_clave(CLAVE, f)
    return f


def test_la_contrasena_se_guarda_cifrada_y_con_permisos_privados(fichero):
    assert stat.S_IMODE(fichero.stat().st_mode) == 0o600
    texto = fichero.read_text()
    assert CLAVE not in texto and "contraseña" not in texto
    assert set(json.loads(texto)) >= {"sal", "resumen", "secreto"}


@pytest.mark.parametrize("clave", ["", "corta", "x" * 11, "x" * 201])
def test_no_acepta_contrasenas_cortas_ni_gigantes(tmp_path, clave):
    with pytest.raises(ClaveInvalida):
        guardar_clave(clave, tmp_path / "a.json")
    assert not (tmp_path / "a.json").exists()


def test_verificar_acepta_solo_la_correcta(fichero):
    a = Acceso(exigido=True, fichero=fichero)
    assert a.verificar(CLAVE)
    for mala in ("", "otra-contraseña-larga", CLAVE + "x", CLAVE.upper(), "x" * 5000):
        assert not a.verificar(mala)


def test_sin_fichero_o_con_fichero_roto_no_entra_nadie(tmp_path):
    a = Acceso(exigido=True, fichero=tmp_path / "no-existe.json")
    assert not a.hay_clave() and not a.verificar(CLAVE)
    roto = tmp_path / "roto.json"
    roto.write_text("{no es json")
    b = Acceso(exigido=True, fichero=roto)
    assert not b.hay_clave() and not b.verificar(CLAVE)
    with pytest.raises(RuntimeError):
        b.emitir_sesion()


def test_la_sesion_es_valida_y_caduca(fichero):
    reloj = [1_000_000.0]
    a = Acceso(exigido=True, fichero=fichero, reloj=lambda: reloj[0])
    token = a.emitir_sesion()
    assert a.sesion_valida(token)
    reloj[0] += modulo.DURACION_SESION_S + 1
    assert not a.sesion_valida(token)


def test_una_sesion_manipulada_o_inventada_no_vale(fichero):
    a = Acceso(exigido=True, fichero=fichero)
    token = a.emitir_sesion()
    parte, firma = token.split(".")
    for malo in (
        None,
        "",
        "basura",
        "a.b",
        token + "x",
        f"{parte}.{'0' * 64}",
        f"{parte}x.{firma}",
        "x" * 1000,
        f"{parte}.{firma}.{firma}",
        f"{parte}.ñandú",
        "ñ.ñ",
    ):
        assert not a.sesion_valida(malo)
    # firmada con otro secreto (otra contraseña) deja de valer
    guardar_clave("otra-contraseña-distinta", fichero)
    assert not a.sesion_valida(token)


def test_el_limitador_reserva_cada_intento_y_se_libera_con_el_tiempo():
    reloj = [0.0]
    lim = Limitador(reloj=lambda: reloj[0])
    assert [lim.reservar() for _ in range(modulo.INTENTOS)] == [True] * modulo.INTENTOS
    assert lim.reservar() is False and lim.bloqueado()
    reloj[0] += modulo.BLOQUEO_S + 1
    assert not lim.bloqueado() and lim.reservar() is True


def test_un_acierto_devuelve_los_intentos_gastados():
    lim = Limitador()
    for _ in range(modulo.INTENTOS - 1):
        assert lim.reservar()
    lim.acierto()
    assert all(lim.reservar() for _ in range(modulo.INTENTOS))


def test_con_muchos_intentos_a_la_vez_solo_pasan_los_permitidos():
    import threading

    lim = Limitador()
    resultados: list[bool] = []
    barrera = threading.Barrier(40)

    def intento():
        barrera.wait()
        resultados.append(lim.reservar())

    hilos = [threading.Thread(target=intento) for _ in range(40)]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join()
    assert sum(resultados) == modulo.INTENTOS


def test_la_misma_contrasena_con_otra_normalizacion_unicode_entra(tmp_path):
    import unicodedata

    f = tmp_path / "a.json"
    guardar_clave(unicodedata.normalize("NFC", "contraseña-larga-ñandú"), f)
    a = Acceso(exigido=True, fichero=f)
    assert a.verificar(unicodedata.normalize("NFD", "contraseña-larga-ñandú"))


def test_el_login_aguanta_una_rafaga_de_peticiones_simultaneas(fichero):
    import threading

    c, _ = app_con_login(fichero)
    codigos: list[int] = []

    def peticion():
        codigos.append(c.post("/entrar", content="clave=mal-mal-mal-mal", headers=FORM).status_code)

    hilos = [threading.Thread(target=peticion) for _ in range(30)]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join()
    assert codigos.count(401) == modulo.INTENTOS and codigos.count(429) == 30 - modulo.INTENTOS


def test_un_cuerpo_enorme_en_la_entrada_se_rechaza(fichero):
    c, _ = app_con_login(fichero)
    r = c.post("/entrar", content="clave=" + "x" * 20000, headers=FORM)
    assert r.status_code == 413 and "set-cookie" not in r.headers


def app_con_login(fichero, ops=None):
    acceso = Acceso(exigido=True, fichero=fichero)
    app = crear_app(
        ajustes=lambda: Settings(),
        estado=lambda a, p: {"version": "x"},
        competidores=ops,
        acceso=acceso,
        portada=Portada(
            fuentes={b: lambda p, a, t: None for b in ("pendiente", "salud", "gasto", "radar")}
        ),
    )
    return TestClient(app, base_url="http://127.0.0.1:8742", follow_redirects=False), acceso


FORM = {"content-type": "application/x-www-form-urlencoded"}


def test_sin_sesion_todo_redirige_a_entrar_menos_lo_publico(fichero):
    c, _ = app_con_login(fichero)
    for ruta in (
        "/",
        "/corridas",
        "/competidores",
        "/ajustes",
        "/ideas",
        "/senales",
        "/piezas",
        "/publicaciones",
    ):
        r = c.get(ruta)
        assert r.status_code == 303 and r.headers["location"] == "/entrar", ruta
    assert c.get("/estaticos/panel.css").status_code == 200
    assert c.get("/salud").text == "ok"
    assert c.get("/entrar").status_code == 200


def test_sin_sesion_las_acciones_no_se_ejecutan(fichero):
    llamadas = []
    ops = Operaciones(decidir=lambda i, e: llamadas.append((i, e)) or True, detalle=list)
    c, _ = app_con_login(fichero, ops)
    assert c.post("/competidores/2/aprobar").status_code == 303
    assert c.post("/competidores/revisar").status_code == 303
    assert (
        c.post("/ajustes/corrida_nocturna_activa", content="valor=on", headers=FORM).headers[
            "location"
        ]
        == "/entrar"
    )
    assert llamadas == []


def test_entrar_con_la_contrasena_correcta_abre_la_sesion(fichero):
    c, _ = app_con_login(fichero)
    r = c.post("/entrar", content=f"clave={CLAVE}".replace("ñ", "%C3%B1"), headers=FORM)
    assert r.status_code == 303 and r.headers["location"] == "/"
    cookie = r.headers["set-cookie"].lower()
    assert (
        "httponly" in cookie
        and "samesite=strict" in cookie
        and "path=/" in cookie
        and "max-age=" in cookie
    )
    assert c.get("/").status_code == 200
    assert c.get("/entrar").status_code == 303  # ya dentro, no hace falta el formulario


def test_contrasena_incorrecta_da_401_sin_cookie(fichero):
    c, _ = app_con_login(fichero)
    r = c.post("/entrar", content="clave=mal-mal-mal-mal", headers=FORM)
    assert (
        r.status_code == 401 and "Contraseña incorrecta" in r.text and "set-cookie" not in r.headers
    )
    assert c.get("/").status_code == 303


def test_tras_cinco_fallos_ni_la_correcta_entra(fichero):
    c, _ = app_con_login(fichero)
    for _ in range(modulo.INTENTOS):
        c.post("/entrar", content="clave=mal-mal-mal-mal", headers=FORM)
    r = c.post("/entrar", content="clave=" + CLAVE.replace("ñ", "%C3%B1"), headers=FORM)
    assert r.status_code == 429 and "set-cookie" not in r.headers


def test_salir_borra_la_sesion(fichero):
    c, _ = app_con_login(fichero)
    c.post("/entrar", content="clave=" + CLAVE.replace("ñ", "%C3%B1"), headers=FORM)
    assert c.get("/").status_code == 200
    r = c.post("/salir")
    assert r.headers["location"] == "/entrar"
    borrada = r.headers["set-cookie"].lower()  # lo borra el servidor, no el test
    assert "panel_sesion=" in borrada and ("max-age=0" in borrada or "1970" in borrada)
    assert c.get("/").status_code == 303


def test_una_cookie_falsa_no_abre_el_panel(fichero):
    c, _ = app_con_login(fichero)
    c.cookies.set("panel_sesion", "eyJleHAiOjk5OTk5OTk5OTl9.firma-falsa")
    assert c.get("/").status_code == 303


def test_no_se_puede_entrar_desde_otra_web(fichero):
    c, _ = app_con_login(fichero)
    r = c.post(
        "/entrar",
        content="clave=" + CLAVE.replace("ñ", "%C3%B1"),
        headers={**FORM, "origin": "https://malvado.example"},
    )
    assert r.status_code == 403 and "set-cookie" not in r.headers
    r = c.post("/entrar", content="clave=x", headers={**FORM, "sec-fetch-site": "cross-site"})
    assert r.status_code == 403


def test_sin_contrasena_configurada_la_pagina_lo_explica_y_nadie_entra(tmp_path):
    c, _ = app_con_login(tmp_path / "nada.json")
    r = c.get("/entrar")
    assert "fabrica panel-clave" in r.text and 'type="password"' not in r.text
    assert c.post("/entrar", content="clave=cualquier-cosa-larga", headers=FORM).status_code == 401
    assert c.get("/").status_code == 303


def test_la_pagina_de_entrada_no_enseña_el_menu_y_dentro_si_hay_salir(fichero):
    c, _ = app_con_login(fichero)
    assert "Principal" not in c.get("/entrar").text
    c.post("/entrar", content="clave=" + CLAVE.replace("ñ", "%C3%B1"), headers=FORM)
    dentro = c.get("/p/prueba/").text
    assert 'action="/salir"' in dentro and "Ajustes" in dentro and "Por aprobar" in dentro
