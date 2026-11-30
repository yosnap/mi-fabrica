"""Servicio de publicación desde Ajustes: guardado, copia .bak, secretos y prueba de conexión."""

import json
import stat
from urllib.parse import urlencode

import httpx
import pytest
from fastapi.testclient import TestClient

from fabrica.panel.ajustes import OperacionesAjustes
from fabrica.panel.app import crear_app
from fabrica.perfiles import claves, ficha
from fabrica.publicacion import configuracion as conf
from fabrica.publicacion import destinos
from fabrica.settings import Settings

PERFIL = "prueba"
CLAVE = "lp_clave_super_secreta"
FORM = {"content-type": "application/x-www-form-urlencoded"}


def _toml() -> str:
    return ficha.fichero("destinos.toml", PERFIL).read_text()


def _transporte(estado=200, cuerpo=None):
    def h(req):
        assert req.headers["authorization"] == f"Bearer {CLAVE}"
        return httpx.Response(estado, json=cuerpo if cuerpo is not None else {})

    return httpx.MockTransport(h)


def test_guardar_linkpost_escribe_clave_600_servicio_y_bak():
    original = _toml()
    conf.guardar(PERFIL, {"servicio": "linkpost", "linkpost_clave": CLAVE})
    assert claves.ajustes_de(PERFIL).linkpost_api_key == CLAVE
    assert stat.S_IMODE(claves.ruta_env(PERFIL).stat().st_mode) == 0o600
    assert destinos.servicio_de(PERFIL) == "linkpost"
    assert (
        ficha.fichero("destinos.toml", PERFIL).with_name("destinos.toml.bak").read_text()
        == original
    )
    assert "[carrusel]" in _toml()  # el resto del fichero sigue
    est = conf.estado(PERFIL)
    assert est["servicio"] == "linkpost" and est["linkpost_definida"] is True
    assert CLAVE not in json.dumps(est)


def test_volver_a_socialbu_y_clave_vacia_conserva_la_guardada():
    conf.guardar(PERFIL, {"servicio": "linkpost", "linkpost_clave": CLAVE})
    conf.guardar(PERFIL, {"servicio": "socialbu", "linkpost_clave": ""})
    assert destinos.servicio_de(PERFIL) == "socialbu"
    assert claves.ajustes_de(PERFIL).linkpost_api_key == CLAVE
    assert _toml().count("servicio") == 1


@pytest.mark.parametrize(
    "datos,texto",
    [
        ({"servicio": "otro"}, "no es válido"),
        ({"servicio": "linkpost", "linkpost_clave": ""}, "Falta la clave"),
        ({"servicio": "linkpost", "linkpost_clave": "abc"}, "lp_"),
    ],
)
def test_guardado_invalido_no_cambia_nada(datos, texto):
    antes = _toml()
    with pytest.raises(conf.ConfiguracionInvalida) as e:
        conf.guardar(PERFIL, datos)
    assert texto in " ".join(e.value.errores) and _toml() == antes


def test_probar_lista_cuentas_sin_secretos():
    claves.guardar_claves(PERFIL, {"LINKPOST_API_KEY": CLAVE})
    cuentas = {
        "data": [{"platform": "instagram", "name": "codeia"}, {"platform": "x", "name": "cx"}]
    }
    ok, msg = conf.probar(PERFIL, _transporte(200, cuentas))
    assert ok and "2 cuenta" in msg and "instagram: codeia" in msg and CLAVE not in msg


def test_probar_error_y_sin_clave():
    assert conf.probar(PERFIL)[0] is False
    claves.guardar_claves(PERFIL, {"LINKPOST_API_KEY": CLAVE})
    ok, msg = conf.probar(PERFIL, _transporte(401, {"message": "Unauthenticated"}))
    assert not ok and "401" in msg and CLAVE not in msg


def _cliente():
    app = crear_app(ajustes=lambda: Settings(), estado=lambda a, p: {})
    return TestClient(app, base_url="http://127.0.0.1:8742", follow_redirects=False)


def _post(c, ruta, **datos):
    return c.post(f"/p/{PERFIL}/ajustes/{ruta}", content=urlencode(datos), headers=FORM)


def test_panel_guarda_y_nunca_reimprime_la_clave():
    c = _cliente()
    r = _post(c, "publicacion", servicio="linkpost", linkpost_clave=CLAVE)
    assert r.status_code == 303 and "aviso=publicacion" in r.headers["location"]
    html = c.get(f"/p/{PERFIL}/ajustes").text
    assert "Servicio de publicación" in html and "data-desplegable" in html
    assert "configurada" in html and CLAVE not in html and "border-left" not in html


def test_panel_rechaza_con_422_y_muestra_el_error():
    r = _post(_cliente(), "publicacion", servicio="linkpost", linkpost_clave="")
    assert r.status_code == 422 and "Falta la clave de Linkpost" in r.text


def _cliente_con_prueba(resultado):
    from fabrica.panel import servicio_publicacion as sp

    app = crear_app(
        ajustes=lambda: Settings(),
        estado=lambda a, p: {},
        operaciones_ajustes=OperacionesAjustes(
            publicacion=sp.OperacionesPublicacion(probar=lambda p: resultado)
        ),
    )
    return TestClient(app, base_url="http://127.0.0.1:8742", follow_redirects=False)


def test_panel_probar_conexion():
    r = _post(
        _cliente_con_prueba((False, "Linkpost ha respondido con un error: 401")),
        "publicacion/probar",
    )
    assert r.status_code == 200 and "aviso-error" in r.text and "401" in r.text
    r = _post(_cliente_con_prueba((True, "Conexión correcta: 1 cuenta(s).")), "publicacion/probar")
    assert "aviso-ok" in r.text and "1 cuenta" in r.text


def test_un_formulario_demasiado_grande_se_rechaza_con_log_y_sin_guardar(caplog):
    import logging

    conf.guardar(PERFIL, {"servicio": "linkpost", "linkpost_clave": CLAVE})
    antes = _toml()
    grande = urlencode({"servicio": "socialbu", "relleno": "x" * (20 * 1024)})
    with caplog.at_level(logging.WARNING, logger="fabrica.panel"):
        r = _cliente().post(f"/p/{PERFIL}/ajustes/publicacion", content=grande, headers=FORM)
    assert r.status_code == 413 and "El formulario es demasiado grande" in r.text
    assert _toml() == antes and destinos.servicio_de(PERFIL) == "linkpost"
    assert "/ajustes/publicacion" in caplog.text and "xxxxxxxx" not in caplog.text


def test_si_falla_fijar_el_servicio_no_cambia_ningun_fichero(monkeypatch):
    carpeta = ficha.carpeta(PERFIL)

    def foto():
        return {
            r.name: (r.read_bytes(), stat.S_IMODE(r.stat().st_mode))
            for r in carpeta.iterdir()
            if r.is_file() and not r.name.endswith(".lock")
        }

    antes = foto()

    def falla(perfil, servicio):
        raise ficha.FichaInvalida("destinos.toml roto")

    monkeypatch.setattr(conf, "_fijar_servicio", falla)
    with pytest.raises(ficha.FichaInvalida):
        conf.guardar(PERFIL, {"servicio": "linkpost", "linkpost_clave": CLAVE})
    assert foto() == antes
