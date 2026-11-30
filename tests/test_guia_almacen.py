"""Almacén de guías: Bunny, Drive, selección por perfil y configuración incompleta. Sin red real."""

import json

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from fabrica.guia import almacen
from fabrica.guia.bunny import Bunny, host_de
from fabrica.guia.drive import Drive
from fabrica.perfiles import ficha
from fabrica.settings import Settings

CLAVE_BUNNY = "clave-secreta-de-la-zona"


@pytest.fixture
def pdf(tmp_path):
    ruta = tmp_path / "guia.pdf"
    ruta.write_bytes(b"%PDF-1.7 contenido")
    return ruta


def _cliente(manejador) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(manejador))


def _bunny(cliente, **extra) -> Bunny:
    datos = {"clave": CLAVE_BUNNY, "zona": "mi-zona", "url_publica": "https://cdn.ejemplo.net/"}
    return Bunny(**{**datos, **extra}, cliente=cliente)


def test_bunny_sube_con_put_y_access_key_y_devuelve_la_url_publica(pdf):
    vistas = []

    def manejador(peticion: httpx.Request) -> httpx.Response:
        vistas.append(peticion)
        return httpx.Response(201, json={"HttpCode": 201})

    url = _bunny(_cliente(manejador), carpeta="guias/2026").subir(pdf, "a-guia.pdf")
    (p,) = vistas
    assert p.method == "PUT"
    assert str(p.url) == "https://storage.bunnycdn.com/mi-zona/guias/2026/a-guia.pdf"
    assert p.headers["AccessKey"] == CLAVE_BUNNY
    assert p.content == b"%PDF-1.7 contenido"
    assert url == "https://cdn.ejemplo.net/guias/2026/a-guia.pdf"


def test_bunny_usa_el_host_de_la_region():
    assert host_de("") == "storage.bunnycdn.com"
    assert host_de("ny") == "ny.storage.bunnycdn.com"
    assert host_de("Storage.Ejemplo.com") == "storage.ejemplo.com"
    with pytest.raises(almacen.ErrorDeSubida):
        host_de("mal host/")


def test_bunny_sin_carpeta_cuelga_de_la_raiz(pdf):
    vistas = []
    url = _bunny(_cliente(lambda p: vistas.append(p) or httpx.Response(201))).subir(pdf, "g.pdf")
    assert str(vistas[0].url) == "https://storage.bunnycdn.com/mi-zona/g.pdf"
    assert url == "https://cdn.ejemplo.net/g.pdf"


@pytest.mark.parametrize("estado", [401, 403, 500])
def test_bunny_con_error_http_lanza_sin_mostrar_la_clave(pdf, estado):
    almacen_ = _bunny(_cliente(lambda p: httpx.Response(estado, text=CLAVE_BUNNY)))
    with pytest.raises(almacen.ErrorDeSubida) as e:
        almacen_.subir(pdf, "g.pdf")
    assert CLAVE_BUNNY not in str(e.value)


def test_bunny_con_fallo_de_red_lanza_error_de_subida(pdf):
    def cae(peticion):
        raise httpx.ConnectError("sin red", request=peticion)

    with pytest.raises(almacen.ErrorDeSubida, match="ConnectError"):
        _bunny(_cliente(cae)).subir(pdf, "g.pdf")


@pytest.mark.parametrize("nombre", ["../x.pdf", "a/b.pdf", "", "con espacio.pdf"])
def test_nombres_de_fichero_no_validos_se_rechazan(pdf, nombre):
    with pytest.raises(almacen.ErrorDeSubida):
        _bunny(_cliente(lambda p: httpx.Response(201))).subir(pdf, nombre)


def test_bunny_incompleto_dice_que_falta_sin_valores():
    a = Settings(_env_file=None, bunny_storage_clave=CLAVE_BUNNY, bunny_storage_zona="")
    with pytest.raises(almacen.AlmacenIncompleto) as e:
        Bunny.desde_ajustes(a)
    texto = str(e.value)
    assert "BUNNY_STORAGE_ZONA" in texto and "BUNNY_URL_PUBLICA" in texto
    assert "BUNNY_STORAGE_CLAVE" not in texto and CLAVE_BUNNY not in texto


# ── Drive ────────────────────────────────────────────────────────────────────


@pytest.fixture
def cuenta(tmp_path):
    privada = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = privada.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode()
    publica = privada.public_key()
    ruta = tmp_path / "cuenta.json"
    ruta.write_text(json.dumps({"client_email": "bot@proyecto.iam", "private_key": pem}))
    return ruta, publica, pem


def _drive_falso(publica, respuestas=None):
    """Cliente simulado de Google: token, subida multipart y permiso. Devuelve (cliente, vistas)."""
    vistas: list[httpx.Request] = []
    respuestas = respuestas or {}

    def manejador(p: httpx.Request) -> httpx.Response:
        vistas.append(p)
        ruta = p.url.path
        if ruta == "/token":
            reclamo = jwt.decode(
                dict(x.split("=") for x in p.content.decode().split("&"))["assertion"],
                publica,
                algorithms=["RS256"],
                audience="https://oauth2.googleapis.com/token",
            )
            assert reclamo["iss"] == "bot@proyecto.iam"
            return httpx.Response(respuestas.get("token", 200), json={"access_token": "tok"})
        if ruta == "/drive/v3/files" and p.method == "GET":
            return httpx.Response(200, json={"files": respuestas.get("existentes", [])})
        if ruta == "/drive/v3/files/ID123" and p.method == "DELETE":
            return httpx.Response(204)
        if ruta == "/upload/drive/v3/files":
            if respuestas.get("subida_no_json"):
                return httpx.Response(200, content=b"<html>no json</html>")
            return httpx.Response(respuestas.get("subida", 200), json={"id": "ID123"})
        if ruta == "/drive/v3/files/ID123/permissions":
            return httpx.Response(respuestas.get("permiso", 200), json={})
        return httpx.Response(404)

    return _cliente(manejador), vistas


def test_drive_sube_da_permiso_por_enlace_y_devuelve_el_enlace(cuenta, pdf):
    ruta, publica, _ = cuenta
    a = Settings(_env_file=None, drive_cuenta_servicio=str(ruta), drive_carpeta_id="CARPETA")
    cliente, vistas = _drive_falso(publica)
    url = Drive.desde_ajustes(a, cliente).subir(pdf, "a-guia.pdf")
    assert url == "https://drive.google.com/file/d/ID123/view"
    _token, busqueda, subida, permiso = vistas
    assert (
        "name='a-guia.pdf' and 'CARPETA' in parents and trashed=false" == busqueda.url.params["q"]
    )
    assert subida.headers["Authorization"] == "Bearer tok"
    assert b'"parents": ["CARPETA"]' in subida.content and b"%PDF-1.7" in subida.content
    assert b'"name": "a-guia.pdf"' in subida.content
    assert json.loads(permiso.content) == {"role": "reader", "type": "anyone"}


@pytest.mark.parametrize(
    ("fallo", "texto"),
    [("token", "cuenta de servicio"), ("subida", "al subir"), ("permiso", "pública por enlace")],
)
def test_drive_con_error_en_cada_paso_lanza_error_de_subida(cuenta, pdf, fallo, texto):
    ruta, publica, pem = cuenta
    a = Settings(_env_file=None, drive_cuenta_servicio=str(ruta), drive_carpeta_id="C")
    cliente, _ = _drive_falso(publica, {fallo: 403})
    with pytest.raises(almacen.ErrorDeSubida, match=texto) as e:
        Drive.desde_ajustes(a, cliente).subir(pdf, "g.pdf")
    assert pem not in str(e.value)


def test_drive_incompleto_o_con_json_malo_lo_dice_sin_valores(tmp_path):
    vacio = Settings(_env_file=None)
    with pytest.raises(almacen.AlmacenIncompleto, match="DRIVE_CUENTA_SERVICIO, DRIVE_CARPETA_ID"):
        Drive.desde_ajustes(vacio)
    inexistente = Settings(
        _env_file=None, drive_cuenta_servicio="/no/existe.json", drive_carpeta_id="C"
    )
    with pytest.raises(almacen.AlmacenIncompleto, match="no existe"):
        Drive.desde_ajustes(inexistente)
    roto = tmp_path / "roto.json"
    roto.write_text(json.dumps({"client_email": "x", "private_key": ""}))
    a = Settings(_env_file=None, drive_cuenta_servicio=str(roto), drive_carpeta_id="C")
    with pytest.raises(almacen.AlmacenIncompleto, match="private_key"):
        Drive.desde_ajustes(a)


# ── Selección por perfil ─────────────────────────────────────────────────────


def _configurar_perfil(almacen_guias: str | None, env: str = ""):
    carpeta = ficha.carpeta("prueba")
    toml = carpeta / "perfil.toml"
    base = "".join(
        l for l in toml.read_text().splitlines(True) if not l.startswith("almacen_guias")
    )
    toml.write_text(base + (f'almacen_guias = "{almacen_guias}"\n' if almacen_guias else ""))
    (carpeta / "env").write_text(env)
    (carpeta / "env").chmod(0o600)


def test_sin_almacen_en_la_ficha_no_se_sube_nada():
    _configurar_perfil(None)
    assert almacen.almacen_de("prueba") is None


def test_el_perfil_elige_bunny_o_drive(cuenta):
    ruta, _, _ = cuenta
    _configurar_perfil(
        "bunny",
        "BUNNY_STORAGE_CLAVE=k\nBUNNY_STORAGE_ZONA=z\nBUNNY_URL_PUBLICA=https://cdn.x\n",
    )
    assert isinstance(almacen.almacen_de("prueba"), Bunny)
    _configurar_perfil("drive", f"DRIVE_CUENTA_SERVICIO={ruta}\nDRIVE_CARPETA_ID=C\n")
    assert isinstance(almacen.almacen_de("prueba"), Drive)


def test_perfil_con_almacen_pero_sin_credenciales_dice_que_falta():
    _configurar_perfil("bunny", "BUNNY_STORAGE_ZONA=z\n")
    with pytest.raises(almacen.AlmacenIncompleto, match="BUNNY_STORAGE_CLAVE"):
        almacen.almacen_de("prueba")


def test_un_almacen_desconocido_en_la_ficha_es_ficha_invalida():
    _configurar_perfil("s3")
    with pytest.raises(ficha.FichaInvalida, match="almacen_guias"):
        ficha.cargar("prueba")


def test_drive_con_respuesta_que_no_es_json_lanza_error_de_subida(cuenta, pdf):
    ruta, publica, _ = cuenta
    a = Settings(_env_file=None, drive_cuenta_servicio=str(ruta), drive_carpeta_id="C")
    cliente, _ = _drive_falso(publica, {"subida_no_json": True})
    with pytest.raises(almacen.ErrorDeSubida, match="no válida"):
        Drive.desde_ajustes(a, cliente).subir(pdf, "g.pdf")


def test_drive_borra_el_fichero_si_falla_el_permiso(cuenta, pdf):
    ruta, publica, _ = cuenta
    a = Settings(_env_file=None, drive_cuenta_servicio=str(ruta), drive_carpeta_id="C")
    cliente, vistas = _drive_falso(publica, {"permiso": 403})
    with pytest.raises(almacen.ErrorDeSubida, match="pública por enlace"):
        Drive.desde_ajustes(a, cliente).subir(pdf, "g.pdf")
    assert [v.method for v in vistas][-1] == "DELETE"
    assert vistas[-1].url.path == "/drive/v3/files/ID123"


def test_drive_reutiliza_el_fichero_existente_sin_subir_otro(cuenta, pdf):
    ruta, publica, _ = cuenta
    a = Settings(_env_file=None, drive_cuenta_servicio=str(ruta), drive_carpeta_id="C")
    cliente, vistas = _drive_falso(publica, {"existentes": [{"id": "ID123"}]})
    url = Drive.desde_ajustes(a, cliente).subir(pdf, "g.pdf")
    assert url == "https://drive.google.com/file/d/ID123/view"
    assert not any(v.url.path == "/upload/drive/v3/files" for v in vistas)


@pytest.mark.parametrize("publica", ["http://cdn.x", "cdn.x", "ftp://cdn.x"])
def test_bunny_exige_https_en_la_url_publica_sin_mostrar_secretos(publica):
    a = Settings(
        _env_file=None,
        bunny_storage_clave="k-secreta",
        bunny_storage_zona="z",
        bunny_url_publica=publica,
    )
    with pytest.raises(almacen.AlmacenIncompleto, match="https://") as e:
        Bunny.desde_ajustes(a)
    assert "k-secreta" not in str(e.value)
