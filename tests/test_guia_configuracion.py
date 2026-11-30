"""Configuración del almacén de guías desde Ajustes: guardado, validación, secretos y prueba de conexión."""

import json
import logging
import stat
from urllib.parse import urlencode

import httpx
import pytest
from fastapi.testclient import TestClient

from fabrica.guia import configuracion as conf
from fabrica.guia.drive import Drive
from fabrica.panel.ajustes import OperacionesAjustes
from fabrica.panel.app import crear_app
from fabrica.perfiles import claves, ficha
from fabrica.settings import Settings

PERFIL = "prueba"
SECRETO = "clave-super-secreta-123"
CUENTA = json.dumps(
    {"client_email": "bot@proyecto.iam", "private_key": "-----PRIVADA-SECRETA-----"}
)
BUNNY = {
    "almacen": "bunny",
    "bunny_zona": "mi-zona",
    "bunny_clave": SECRETO,
    "bunny_url_publica": "https://cdn.ejemplo.net/",
    "bunny_region": "ny",
    "bunny_carpeta": "guias",
}
FORM = {"content-type": "application/x-www-form-urlencoded"}


def _env() -> str:
    return claves.ruta_env(PERFIL).read_text()


def _toml() -> str:
    return ficha.fichero("perfil.toml", PERFIL).read_text()


def test_guardar_bunny_escribe_env_600_y_elige_el_almacen():
    conf.guardar(PERFIL, BUNNY)
    ruta = claves.ruta_env(PERFIL)
    assert stat.S_IMODE(ruta.stat().st_mode) == 0o600
    env = claves.leer(PERFIL)
    assert env["BUNNY_STORAGE_CLAVE"] == SECRETO and env["BUNNY_STORAGE_ZONA"] == "mi-zona"
    assert env["BUNNY_URL_PUBLICA"] == "https://cdn.ejemplo.net"
    assert env["SOCIALBU_API_KEY"] == "k"  # las demás claves se respetan
    assert ficha.cargar(PERFIL).almacen_guias == "bunny"
    a = claves.ajustes_de(PERFIL)  # lo que lee el alojamiento
    assert a.bunny_storage_region == "ny" and a.bunny_storage_carpeta == "guias"


def test_clave_vacia_no_sobrescribe_y_el_estado_no_devuelve_secretos():
    conf.guardar(PERFIL, BUNNY)
    conf.guardar(PERFIL, {**BUNNY, "bunny_clave": "", "bunny_zona": "otra"})
    assert claves.leer(PERFIL)["BUNNY_STORAGE_CLAVE"] == SECRETO
    e = conf.estado(PERFIL)
    assert e["bunny"]["clave_definida"] is True and e["bunny"]["zona"] == "otra"
    assert SECRETO not in json.dumps(e)


@pytest.mark.parametrize(
    ("cambio", "texto"),
    [
        ({"bunny_url_publica": "http://cdn.ejemplo.net"}, "https://"),
        ({"bunny_zona": ""}, "zona"),
        ({"bunny_url_publica": ""}, "URL pública"),
        ({"bunny_region": "mal host/"}, "región"),
        ({"bunny_carpeta": "../x"}, "carpeta"),
    ],
)
def test_validacion_de_bunny_da_errores_claros_sin_valores(cambio, texto):
    with pytest.raises(conf.ConfiguracionInvalida) as e:
        conf.guardar(PERFIL, {**BUNNY, **cambio})
    assert texto in " ".join(e.value.errores)
    assert SECRETO not in str(e.value)
    assert "BUNNY_STORAGE_ZONA" not in _env()  # no se guardó nada


def test_bunny_sin_clave_previa_exige_la_clave():
    with pytest.raises(conf.ConfiguracionInvalida) as e:
        conf.guardar(PERFIL, {**BUNNY, "bunny_clave": ""})
    assert "clave" in " ".join(e.value.errores)


def test_almacen_ninguno_quita_la_eleccion_y_conserva_las_claves():
    conf.guardar(PERFIL, BUNNY)
    conf.guardar(PERFIL, {"almacen": ""})
    assert ficha.cargar(PERFIL).almacen_guias == ""
    assert "almacen_guias" not in _toml()
    assert claves.leer(PERFIL)["BUNNY_STORAGE_CLAVE"] == SECRETO


def test_el_toml_conserva_el_resto_y_la_clave_va_antes_de_las_tablas():
    ruta = ficha.fichero("perfil.toml", PERFIL)
    ruta.write_text(ruta.read_text() + '\n[marca]\ncolor = "#112233"\n')
    conf.guardar(PERFIL, BUNNY)
    texto = _toml()
    assert texto.index("almacen_guias") < texto.index("[marca]")
    assert ficha.cargar(PERFIL).marca.color == "#112233"
    conf.guardar(PERFIL, {**BUNNY, "almacen": "bunny"})
    assert _toml().count("almacen_guias") == 1


def test_drive_con_json_pegado_lo_guarda_en_la_ficha_con_600():
    conf.guardar(
        PERFIL, {"almacen": "drive", "drive_carpeta_id": "CARPETA123", "drive_cuenta_json": CUENTA}
    )
    destino = ficha.carpeta(PERFIL) / conf.FICHERO_CUENTA
    assert stat.S_IMODE(destino.stat().st_mode) == 0o600
    assert claves.leer(PERFIL)["DRIVE_CUENTA_SERVICIO"] == str(destino)
    e = conf.estado(PERFIL)
    assert e["almacen"] == "drive" and e["drive"]["cuenta_definida"] is True
    assert "PRIVADA-SECRETA" not in json.dumps(e)


def test_drive_con_ruta_o_json_malos_no_guarda_y_no_cita_el_contenido():
    base = {"almacen": "drive", "drive_carpeta_id": "CARPETA123"}
    with pytest.raises(conf.ConfiguracionInvalida) as e:
        conf.guardar(PERFIL, {**base, "drive_cuenta_json": '{"private_key": "SECRETO-X"}'})
    assert "client_email" in " ".join(e.value.errores) and "SECRETO-X" not in str(e.value)
    with pytest.raises(conf.ConfiguracionInvalida):
        conf.guardar(PERFIL, {**base, "drive_cuenta_ruta": "/no/existe.json"})
    with pytest.raises(conf.ConfiguracionInvalida):
        conf.guardar(PERFIL, {**base, "drive_cuenta_json": "no es json"})
    with pytest.raises(conf.ConfiguracionInvalida) as e:
        conf.guardar(PERFIL, {"almacen": "drive"})
    assert "carpeta" in " ".join(e.value.errores) and "cuenta" in " ".join(e.value.errores)
    assert "DRIVE_" not in _env()


def test_drive_con_ruta_valida_la_guarda(tmp_path):
    fichero = tmp_path / "cuenta.json"
    fichero.write_text(CUENTA)
    conf.guardar(
        PERFIL,
        {"almacen": "drive", "drive_carpeta_id": "CARPETA123", "drive_cuenta_ruta": str(fichero)},
    )
    assert claves.leer(PERFIL)["DRIVE_CUENTA_SERVICIO"] == str(fichero)


def test_almacen_desconocido_se_rechaza():
    with pytest.raises(conf.ConfiguracionInvalida):
        conf.guardar(PERFIL, {"almacen": "dropbox"})


def test_guardar_no_deja_secretos_en_los_logs(caplog):
    caplog.set_level(logging.DEBUG)
    conf.guardar(PERFIL, BUNNY)
    assert SECRETO not in caplog.text


def _cliente(manejador) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(manejador))


def test_probar_bunny_sube_y_borra_un_pdf_de_prueba():
    conf.guardar(PERFIL, BUNNY)
    vistas = []

    def manejador(p: httpx.Request) -> httpx.Response:
        vistas.append(p)
        return httpx.Response(201 if p.method == "PUT" else 200, json={})

    ok, mensaje = conf.probar(PERFIL, _cliente(manejador))
    assert ok and "correcta" in mensaje
    put, delete = vistas
    assert (put.method, delete.method) == ("PUT", "DELETE")
    assert put.url == delete.url and put.content.startswith(b"%PDF")
    assert put.headers["AccessKey"] == SECRETO


def test_probar_bunny_con_clave_rechazada_falla_sin_mostrar_la_clave():
    conf.guardar(PERFIL, BUNNY)
    ok, mensaje = conf.probar(PERFIL, _cliente(lambda p: httpx.Response(401)))
    assert not ok and "401" in mensaje and SECRETO not in mensaje


def test_probar_avisa_si_sube_pero_no_borra():
    conf.guardar(PERFIL, BUNNY)
    respuestas = {"PUT": 201, "DELETE": 500}
    ok, mensaje = conf.probar(PERFIL, _cliente(lambda p: httpx.Response(respuestas[p.method])))
    assert ok and "no se pudo borrar" in mensaje


def test_probar_sin_almacen_o_incompleto_lo_dice():
    ok, mensaje = conf.probar(PERFIL, _cliente(lambda p: httpx.Response(200)))
    assert not ok and "no tiene almacén" in mensaje
    toml = ficha.fichero("perfil.toml", PERFIL)
    toml.write_text(toml.read_text() + 'almacen_guias = "bunny"\n')
    ok, mensaje = conf.probar(PERFIL, _cliente(lambda p: httpx.Response(200)))
    assert not ok and "BUNNY_STORAGE_CLAVE" in mensaje


def test_probar_drive_sube_y_borra(monkeypatch):
    conf.guardar(
        PERFIL, {"almacen": "drive", "drive_carpeta_id": "CARPETA123", "drive_cuenta_json": CUENTA}
    )
    monkeypatch.setattr(Drive, "_token", lambda self, cliente: "tok")
    vistas, busquedas = [], []

    def manejador(p: httpx.Request) -> httpx.Response:
        vistas.append((p.method, p.url.path))
        if p.url.path == "/drive/v3/files" and p.method == "GET":
            busquedas.append(1)
            return httpx.Response(
                200, json={"files": [] if len(busquedas) == 1 else [{"id": "ID9"}]}
            )
        if p.url.path == "/upload/drive/v3/files":
            return httpx.Response(200, json={"id": "ID9"})
        return httpx.Response(200, json={})

    ok, _ = conf.probar(PERFIL, _cliente(manejador))
    assert ok
    assert ("DELETE", "/drive/v3/files/ID9") in vistas
    assert ("POST", "/drive/v3/files/ID9/permissions") in vistas


# ---- Panel ----


def _app(op_guias=None):
    def leer(perfil):
        return {
            "interruptores": [],
            "bot": None,
            "datos": [],
            "claves": [],
            "historial": [],
            "guias": conf.estado(perfil),
        }

    op = OperacionesAjustes(leer=leer)
    if op_guias is not None:
        op.almacen_guias = op_guias
    app = crear_app(ajustes=lambda: Settings(), estado=lambda a, p: {}, operaciones_ajustes=op)
    return TestClient(app, base_url="http://127.0.0.1:8742", follow_redirects=False)


def test_la_pagina_muestra_la_seccion_y_nunca_el_secreto():
    conf.guardar(PERFIL, BUNNY)
    html = _app().get(f"/p/{PERFIL}/ajustes").text
    assert "Guías en PDF" in html and "Probar conexión" in html and "configurada" in html
    assert SECRETO not in html and 'value="mi-zona"' in html
    assert "border-left" not in html


def test_guardar_desde_el_panel_redirige_y_aplica():
    c = _app()
    r = c.post(f"/p/{PERFIL}/ajustes/guias", content=urlencode(BUNNY), headers=FORM)
    assert r.status_code == 303 and r.headers["location"].endswith("aviso=guias")
    assert ficha.cargar(PERFIL).almacen_guias == "bunny"
    assert "Guías en PDF guardadas" in c.get(r.headers["location"]).text


def test_un_error_de_validacion_se_enseña_sin_secretos_ni_guardar():
    c = _app()
    datos = {**BUNNY, "bunny_url_publica": "http://mal.example"}
    r = c.post(f"/p/{PERFIL}/ajustes/guias", content=urlencode(datos), headers=FORM)
    assert r.status_code == 422
    assert "https://" in r.text and SECRETO not in r.text and "No se ha guardado nada" in r.text
    assert 'value="mi-zona"' in r.text  # conserva lo no secreto
    assert ficha.cargar(PERFIL).almacen_guias == ""


def test_probar_desde_el_panel_enseña_exito_y_fallo():
    from fabrica.panel.guias import OperacionesGuias

    c = _app(OperacionesGuias(probar=lambda p: (True, "Conexión correcta: ok")))
    assert "Conexión correcta: ok" in c.post(f"/p/{PERFIL}/ajustes/guias/probar").text
    c = _app(OperacionesGuias(probar=lambda p: (False, "Bunny rechazó la clave (401)")))
    r = c.post(f"/p/{PERFIL}/ajustes/guias/probar")
    assert "rechazó la clave" in r.text and "aviso-error" in r.text


def test_probar_con_un_fallo_inesperado_no_da_500():
    from fabrica.panel.guias import OperacionesGuias

    def revienta(perfil):
        raise RuntimeError(SECRETO)

    r = _app(OperacionesGuias(probar=revienta)).post(f"/p/{PERFIL}/ajustes/guias/probar")
    assert r.status_code == 200 and SECRETO not in r.text and "inesperada" in r.text


def test_las_rutas_rechazan_envios_de_otras_webs():
    r = _app().post(
        f"/p/{PERFIL}/ajustes/guias",
        content=urlencode(BUNNY),
        headers={**FORM, "origin": "https://malvado.example"},
    )
    assert r.status_code in (400, 403) and ficha.cargar(PERFIL).almacen_guias == ""


def test_un_formulario_demasiado_grande_se_rechaza_con_log_y_sin_tocar_lo_guardado(caplog):
    conf.guardar(PERFIL, BUNNY)
    antes = _toml()
    c = _app()
    grande = urlencode({"almacen": "", "relleno": "x" * (70 * 1024)})
    with caplog.at_level(logging.WARNING, logger="fabrica.panel"):
        r = c.post(f"/p/{PERFIL}/ajustes/guias", content=grande, headers=FORM)
    assert r.status_code == 413 and "El formulario es demasiado grande" in r.text
    assert "Guías en PDF guardadas" not in r.text
    assert _toml() == antes and ficha.cargar(PERFIL).almacen_guias == "bunny"
    assert "/ajustes/guias" in caplog.text and "xxxxxxxx" not in caplog.text


def test_tras_un_422_la_pagina_sigue_sabiendo_que_hay_clave_y_cuenta():
    conf.guardar(PERFIL, BUNNY)
    c = _app()
    datos = {**BUNNY, "bunny_clave": "", "bunny_url_publica": "http://mal.example"}
    r = c.post(f"/p/{PERFIL}/ajustes/guias", content=urlencode(datos), headers=FORM)
    assert r.status_code == 422
    assert "Configurada. Déjala vacía para conservarla." in r.text
    assert "Aún no hay clave" not in r.text


def _foto_de_la_carpeta() -> dict:
    return {
        r.name: (r.read_bytes(), stat.S_IMODE(r.stat().st_mode))
        for r in ficha.carpeta(PERFIL).iterdir()
        if r.is_file() and not r.name.endswith(".lock")
    }


def test_si_falla_el_ultimo_paso_no_cambia_ningun_fichero(monkeypatch):
    antes = _foto_de_la_carpeta()

    def falla(perfil, almacen):
        raise ficha.FichaInvalida("perfil.toml roto")

    monkeypatch.setattr(conf, "_fijar_almacen", falla)
    with pytest.raises(ficha.FichaInvalida):
        conf.guardar(
            PERFIL,
            {"almacen": "drive", "drive_carpeta_id": "CARPETA123", "drive_cuenta_json": CUENTA},
        )
    assert _foto_de_la_carpeta() == antes
    assert not (ficha.carpeta(PERFIL) / conf.FICHERO_CUENTA).exists()
