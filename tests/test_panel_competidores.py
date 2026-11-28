import threading

import pytest
from fastapi.testclient import TestClient

from fabrica.panel.app import crear_app
from fabrica.panel.competidores import Operaciones
from fabrica.panel.tareas import Tareas
from fabrica.settings import Settings
from fabrica.vigilancia.modelos import ErrorFuente
from fabrica.vigilancia.servicio import CuentaYaExiste

FILAS = [
    {
        "id": 1,
        "plataforma": "youtube",
        "nombre": "Canal <b>Uno</b>",
        "url": "https://yt/1",
        "estado": "aprobado",
        "motivo": "buen canal",
        "piezas": 5,
        "media": 12345.0,
    },
    {
        "id": 2,
        "plataforma": "x",
        "nombre": "@dos",
        "url": "https://x.com/dos",
        "estado": "propuesto",
        "motivo": "La enlaza Uno",
        "piezas": 0,
        "media": None,
    },
    {
        "id": 3,
        "plataforma": "instagram",
        "nombre": "@tres",
        "url": "https://instagram.com/tres/",
        "estado": "descartado",
        "motivo": "",
        "piezas": 0,
        "media": None,
    },
]


class Falsa:
    def __init__(self):
        self.llamadas: list[tuple] = []

    def op(self, **cambios) -> Operaciones:
        def decidir(pf, i, e):
            self.llamadas.append(("decidir", i, e))
            return True

        def dejar(pf, i):
            self.llamadas.append(("dejar", i))
            return True

        def anadir(pf, p, u):
            self.llamadas.append(("anadir", p, u))
            if u == "mal/usuario":
                raise ErrorFuente("no válido")
            if u == "repetida":
                raise CuentaYaExiste("ya estaba")
            if u == "rota":
                raise RuntimeError("base caída")
            return f"@{u} añadido y aprobado (id 9)"

        base = dict(  # noqa: C408
            detalle=lambda pf: FILAS,
            decidir=decidir,
            dejar=dejar,
            anadir=anadir,
            revisar=lambda pf, a: "9 cuentas propuestas",
            flojas=lambda filas: {"Canal <b>Uno</b>": "media baja"},
        )
        base.update(cambios)
        return Operaciones(**base)


def cliente(op: Operaciones) -> TestClient:
    app = crear_app(
        ajustes=lambda: Settings(), estado=lambda a, p: {"version": "x"}, competidores=op
    )
    return TestClient(app, base_url="http://127.0.0.1:8742", follow_redirects=False)


def test_la_lista_agrupa_por_estado_y_escapa_el_texto():
    r = cliente(Falsa().op()).get("/p/prueba/competidores")
    assert r.status_code == 200
    assert "Por decidir (1)" in r.text and "Vigilados (1)" in r.text and "Descartados (1)" in r.text
    assert "<b>Uno</b>" not in r.text and "&lt;b&gt;Uno&lt;/b&gt;" in r.text
    assert "Flojea" in r.text and "12.345 vistas de media" in r.text
    assert "alert(" not in r.text


def test_aprobar_llama_a_decidir_y_vuelve_con_aviso():
    f = Falsa()
    r = cliente(f.op()).post("/p/prueba/competidores/2/aprobar")
    assert r.status_code == 303 and r.headers["location"] == "/p/prueba/competidores?aviso=hecho"
    assert f.llamadas == [("decidir", 2, "aprobado")]


def test_descartar_y_dejar_piden_confirmacion_antes():
    f = Falsa()
    c = cliente(f.op())
    pagina = c.get("/p/prueba/competidores/2/confirmar/descartar")
    assert pagina.status_code == 200 and "@dos" in pagina.text and "Cancelar" in pagina.text
    assert f.llamadas == []  # ver la confirmación no cambia nada
    assert c.get("/p/prueba/competidores/1/confirmar/aprobar").status_code == 404
    assert c.post("/p/prueba/competidores/2/descartar").headers["location"].endswith("hecho")
    assert c.post("/p/prueba/competidores/1/dejar").headers["location"].endswith("hecho")
    assert f.llamadas == [("decidir", 2, "descartado"), ("dejar", 1)]


def test_confirmar_un_competidor_inexistente_vuelve_a_la_lista():
    r = cliente(Falsa().op()).get("/p/prueba/competidores/99/confirmar/dejar")
    assert r.status_code == 303 and r.headers["location"].endswith("nohecho")


def test_una_accion_desconocida_o_ya_decidida_no_rompe():
    c = cliente(Falsa().op(decidir=lambda pf, i, e: False))
    assert c.post("/p/prueba/competidores/2/borrar").headers["location"].endswith("nohecho")
    assert c.post("/p/prueba/competidores/2/aprobar").headers["location"].endswith("nohecho")
    c = cliente(
        Falsa().op(decidir=lambda pf, i, e: (_ for _ in ()).throw(RuntimeError("base caída")))
    )
    assert c.post("/p/prueba/competidores/2/aprobar").headers["location"].endswith("nohecho")


def test_anadir_lee_el_formulario_y_valida():
    f = Falsa()
    c = cliente(f.op())
    r = c.post(
        "/p/prueba/competidores/anadir",
        content="plataforma=x&usuario=%40ana_dev",
        headers={"content-type": "application/x-www-form-urlencoded"},
    )
    assert r.headers["location"].endswith("anadido")
    assert f.llamadas == [("anadir", "x", "@ana_dev")]
    r = c.post(
        "/p/prueba/competidores/anadir",
        content="plataforma=x&usuario=mal%2Fusuario",
        headers={"content-type": "application/x-www-form-urlencoded"},
    )
    assert r.headers["location"].endswith("invalido")
    for usuario, aviso in (("repetida", "yaexiste"), ("rota", "error")):
        r = c.post(
            "/p/prueba/competidores/anadir",
            content=f"plataforma=x&usuario={usuario}",
            headers={"content-type": "application/x-www-form-urlencoded"},
        )
        assert r.headers["location"].endswith(aviso)
    r = c.post(
        "/p/prueba/competidores/anadir",
        content="",
        headers={"content-type": "application/x-www-form-urlencoded"},
    )
    assert r.headers["location"].endswith("invalido")


def test_un_aviso_desconocido_no_se_refleja_en_la_pagina():
    r = cliente(Falsa().op()).get("/p/prueba/competidores?aviso=<script>alert(1)</script>")
    assert "<script>alert" not in r.text and 'role="status"' not in r.text


def test_si_la_base_falla_la_pagina_avisa_en_vez_de_dar_500():
    def roto(pf):
        raise RuntimeError("sin base")

    r = cliente(Falsa().op(detalle=roto)).get("/p/prueba/competidores")
    assert r.status_code == 200 and "No se han podido leer los competidores" in r.text


def test_revisar_corre_en_segundo_plano_y_solo_una_a_la_vez():
    salir = threading.Event()
    arrancada = threading.Event()

    def lenta(pf, a):
        arrancada.set()
        salir.wait(5)
        return "9 cuentas propuestas"

    op = Falsa().op(revisar=lenta)
    c = cliente(op)
    assert c.post("/p/prueba/competidores/revisar").headers["location"].endswith("revision")
    assert arrancada.wait(2)
    assert c.post("/p/prueba/competidores/revisar").headers["location"].endswith("ocupado")
    pagina = c.get("/p/prueba/competidores")
    assert "En marcha" in pagina.text and "actualizar la página" in pagina.text
    assert (
        'http-equiv="refresh"' not in pagina.text
    )  # recargar solo borraría lo que se esté escribiendo
    salir.set()
    for _ in range(100):
        if op.tareas_de("prueba").en_curso is None:
            break
        threading.Event().wait(0.02)
    assert "9 cuentas propuestas" in c.get("/p/prueba/competidores").text


def test_una_revision_que_falla_se_muestra_sin_filtrar_el_error():
    def rota(pf, a):
        raise RuntimeError("clave secreta SK-123")

    op = Falsa().op(revisar=rota)
    c = cliente(op)
    c.post("/p/prueba/competidores/revisar")
    for _ in range(100):
        if op.tareas_de("prueba").en_curso is None:
            break
        threading.Event().wait(0.02)
    texto = c.get("/p/prueba/competidores").text
    assert "Falló: RuntimeError" in texto and "SK-123" not in texto


def test_las_acciones_rechazan_formularios_de_otras_webs():
    f = Falsa()
    c = cliente(f.op())
    for ruta in (
        "/p/prueba/competidores/2/aprobar",
        "/p/prueba/competidores/revisar",
        "/p/prueba/competidores/anadir",
    ):
        r = c.post(ruta, headers={"sec-fetch-site": "cross-site"})
        assert r.status_code == 403
        r = c.post(ruta, headers={"origin": "https://malvado.example"})
        assert r.status_code == 403
    assert f.llamadas == []


def test_tareas_no_lanza_dos_a_la_vez():
    t = Tareas()
    parar = threading.Event()
    assert t.lanzar("a", lambda: parar.wait(5) and "ok" or "ok")
    assert not t.lanzar("b", lambda: "x")
    parar.set()
    for _ in range(100):
        if t.en_curso is None:
            break
        threading.Event().wait(0.02)
    assert t.ultimo and t.ultimo.nombre == "a" and not t.ultimo.fallo


@pytest.mark.parametrize(
    ("plataforma", "usuario", "valido"),
    [
        ("x", "@ana_dev", True),
        ("instagram", "ana.dev", True),
        ("x", "ana/otra", False),
        ("x", "ana?x=1", False),
        ("x", "a", False),
        ("x", "", False),
        ("x", "nombre_demasiado_largo_para_x", False),
        ("tiktok", "ana", False),
        ("youtube", "ana", False),
    ],
)
def test_anadir_cuenta_valida_el_usuario(monkeypatch, plataforma, usuario, valido):
    from fabrica.vigilancia import repositorio
    from fabrica.vigilancia.modelos import ErrorFuente
    from fabrica.vigilancia.servicio import anadir_cuenta

    guardados = []
    monkeypatch.setattr(
        repositorio, "proponer", lambda c, m, aprobado=False: guardados.append((c, aprobado)) or 7
    )
    if valido:
        assert "añadido y aprobado" in anadir_cuenta(plataforma, usuario)
        assert guardados[0][0].identificador == usuario.removeprefix("@").lower()
        assert guardados[0][1] is True  # el alta es de una sola sentencia
    else:
        with pytest.raises(ErrorFuente):
            anadir_cuenta(plataforma, usuario)
        assert guardados == []


def test_anadir_cuenta_ya_existente(monkeypatch):
    from fabrica.vigilancia import repositorio
    from fabrica.vigilancia.servicio import anadir_cuenta

    monkeypatch.setattr(repositorio, "proponer", lambda c, m, aprobado=False: None)
    with pytest.raises(CuentaYaExiste):
        anadir_cuenta("x", "ana")


def test_una_base_lenta_se_lee_una_vez_y_no_cuelga_cada_pagina():
    llamadas = []

    def lenta(pf):
        llamadas.append(1)
        raise RuntimeError("tiempo agotado")

    c = cliente(Falsa().op(detalle=lenta))
    for _ in range(3):
        assert "No se han podido leer" in c.get("/p/prueba/competidores").text
    assert len(llamadas) == 1


def test_la_lista_se_guarda_unos_segundos_y_un_cambio_la_refresca():
    llamadas = []

    def detalle(pf):
        llamadas.append(1)
        return FILAS

    c = cliente(Falsa().op(detalle=detalle))
    c.get("/p/prueba/competidores")
    c.get("/p/prueba/competidores")
    assert len(llamadas) == 1
    c.post("/p/prueba/competidores/2/aprobar")
    c.get("/p/prueba/competidores")
    assert len(llamadas) == 2


def test_flojea_mira_tambien_la_ultima_publicacion(monkeypatch):
    from datetime import UTC, datetime, timedelta

    from fabrica.panel.competidores import _real_flojas

    antigua = datetime.now(UTC) - timedelta(days=200)
    filas = [
        {
            "id": 1,
            "plataforma": "youtube",
            "nombre": "Parado",
            "estado": "aprobado",
            "piezas": 5,
            "media": 1000.0,
            "ultima": antigua,
        },
        {
            "id": 2,
            "plataforma": "youtube",
            "nombre": "Activo",
            "estado": "aprobado",
            "piezas": 5,
            "media": 1000.0,
            "ultima": datetime.now(UTC),
        },
    ]
    assert list(_real_flojas(filas)) == ["Parado"]


def test_las_tareas_son_de_cada_perfil():
    op = Falsa().op()
    assert op.tareas_de("prueba") is op.tareas_de("prueba")
    assert op.tareas_de("prueba") is not op.tareas_de("otro")
