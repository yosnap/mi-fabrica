import json
import stat

import pytest
from fastapi.testclient import TestClient

from fabrica import settings
from fabrica.panel import ajustes
from fabrica.panel.ajustes import OperacionesAjustes
from fabrica.panel.app import crear_app
from fabrica.settings import Settings, ajustes_del_panel, cargar

FORM = {"content-type": "application/x-www-form-urlencoded"}


def escribir(valores, historial=None):
    settings.FICHERO_AJUSTES.write_text(
        json.dumps({"valores": valores, "historial": historial or []})
    )


def test_sin_fichero_los_ajustes_son_los_normales():
    assert ajustes_del_panel() == {}
    assert cargar().corrida_nocturna_activa is False


def test_el_fichero_del_panel_manda_sobre_los_valores_por_defecto():
    escribir({"corrida_nocturna_activa": True, "publicacion_modo": "programar"})
    a = cargar()
    assert a.corrida_nocturna_activa is True and a.publicacion_modo == "programar"


@pytest.mark.parametrize(
    "valores",
    [
        {"sqlite_ruta": "/tmp/x.sqlite"},  # no es un interruptor
        {"telegram_bot_token": "123:abc"},
        {"corrida_nocturna_activa": "true"},  # texto, no booleano
        {"corrida_nocturna_activa": 1},  # un entero no es un booleano
        {"publicacion_modo": "publicar-ya"},  # modo que no existe
        {"publicacion_modo": True},
        {"shorts_automaticos": None},
        "no-es-un-dict",
        ["lista"],
    ],
)
def test_valores_ajenos_o_de_otro_tipo_se_ignoran(valores):
    escribir(valores)
    assert ajustes_del_panel() == {}
    assert cargar().sqlite_ruta == Settings().sqlite_ruta  # nada se coló


@pytest.mark.parametrize("contenido", ["{no es json", "", "[]", '"texto"', "null"])
def test_un_fichero_roto_no_tumba_la_fabrica(contenido):
    settings.FICHERO_AJUSTES.write_text(contenido)
    assert ajustes_del_panel() == {}
    assert cargar().publicacion_modo == "borrador"


def test_guardar_escribe_con_permisos_privados_y_deja_historial():
    anterior, nuevo = ajustes.guardar("shorts_automaticos", True)
    assert (anterior, nuevo) == (False, True)
    assert stat.S_IMODE(settings.FICHERO_AJUSTES.stat().st_mode) == 0o600
    assert cargar().shorts_automaticos is True
    h = ajustes.historial()
    assert h[0]["clave"] == "shorts_automaticos" and h[0]["de"] is False and h[0]["a"] is True
    assert not list(
        settings.FICHERO_AJUSTES.parent.glob("*.tmp")
    )  # la escritura atómica no deja restos


def test_guardar_conserva_los_otros_interruptores_y_ordena_el_historial():
    ajustes.guardar("shorts_automaticos", True)
    ajustes.guardar("publicacion_modo", "programar")
    assert ajustes_del_panel() == {"shorts_automaticos": True, "publicacion_modo": "programar"}
    assert [h["clave"] for h in ajustes.historial()] == ["publicacion_modo", "shorts_automaticos"]


@pytest.mark.parametrize(
    ("clave", "valor"),
    [
        ("sqlite_ruta", "x"),
        ("telegram_bot_token", "x"),
        ("zona_horaria", "UTC"),
        ("shorts_automaticos", "on"),
        ("publicacion_modo", "otro"),
        ("corrida_nocturna_activa", 1),
    ],
)
def test_guardar_rechaza_lo_que_no_es_un_interruptor(clave, valor):
    with pytest.raises(ValueError):
        ajustes.guardar(clave, valor)
    assert not settings.FICHERO_AJUSTES.exists()


def _base_vacia(tmp_path):
    import sqlite3

    ruta = tmp_path / "fabrica.sqlite"
    sqlite3.connect(ruta).close()
    return ruta


def test_la_vista_nunca_incluye_valores_secretos(tmp_path):
    a = Settings(
        sqlite_ruta=_base_vacia(tmp_path),
        telegram_bot_token="123456:TOKEN-SECRETO",
        telegram_chat_id=42,
        youtube_api_key="CLAVE-YOUTUBE",
        brave_api_key="CLAVE-BRAVE",
        socialbu_api_key="CLAVE-SOCIALBU",
        elevenlabs_api_key="CLAVE-VOZ",
        elevenlabs_voice_id="ID-VOZ",
        anthropic_api_key="CLAVE-LLM",
        kie_api_key="CLAVE-KIE",
    )
    texto = str(ajustes.vista(a, "prueba"))
    for secreto in (
        "TOKEN-SECRETO",
        "CLAVE-YOUTUBE",
        "CLAVE-BRAVE",
        "CLAVE-SOCIALBU",
        "CLAVE-VOZ",
        "ID-VOZ",
        "CLAVE-LLM",
        "CLAVE-KIE",
    ):
        assert secreto not in texto
    assert all(ok for _, ok in ajustes.vista(a, "prueba")["claves"][:1])


class Falsa:
    def __init__(self):
        self.guardados: list[tuple] = []
        self.aplicadas = 0
        self.estado = {
            "corrida_nocturna_activa": False,
            "shorts_automaticos": False,
            "producir_aunque_no_pase": False,
            "publicacion_modo": "borrador",
        }
        self.falla_aplicar = False

    def op(self) -> OperacionesAjustes:
        def guardar(clave, valor):
            self.guardados.append((clave, valor))
            self.estado[clave] = valor
            return (None, valor)

        def aplicar():
            self.aplicadas += 1
            if self.falla_aplicar:
                raise RuntimeError("DBOS no lanzado")

        return OperacionesAjustes(
            leer=lambda perfil: ajustes.vista(Settings(**self.estado), perfil),
            guardar=guardar,
            actual=lambda clave: self.estado[clave],
            aplicar_programacion=aplicar,
        )

    def cliente(self) -> TestClient:
        app = crear_app(
            ajustes=lambda: Settings(),
            estado=lambda a, p: {"version": "x"},
            operaciones_ajustes=self.op(),
        )
        return TestClient(app, base_url="http://127.0.0.1:8742", follow_redirects=False)


@pytest.fixture
def f():
    return Falsa()


def test_la_pagina_muestra_interruptores_datos_claves_e_historial(f):
    r = f.cliente().get("/p/prueba/ajustes")
    assert r.status_code == 200
    for texto in (
        "Corrida nocturna",
        "Shorts automáticos",
        "Producir aunque el guion",
        "Modo de publicación",
        "Zona horaria",
        "Todavía no has cambiado nada",
    ):
        assert texto in r.text
    assert "/p/prueba/ajustes/corrida_nocturna_activa/confirmar?valor=on" in r.text
    assert "confirmar?valor=programar" in r.text and "confirmar?valor=borrador" not in r.text


def test_la_confirmacion_explica_que_pasa_y_no_cambia_nada(f):
    c = f.cliente()
    for clave, valor, frase in (
        ("corrida_nocturna_activa", "on", "se producirá un paquete"),
        ("corrida_nocturna_activa", "off", "Se quita la programación"),
        ("publicacion_modo", "programar", "PROGRAMADOS"),
        ("shorts_automaticos", "on", "generará shorts"),
        ("producir_aunque_no_pase", "on", "se producirá igualmente"),
    ):
        r = c.get(f"/p/prueba/ajustes/{clave}/confirmar?valor={valor}")
        assert r.status_code == 200 and frase in r.text, (clave, valor)
    assert f.guardados == [] and f.aplicadas == 0


@pytest.mark.parametrize(
    "ruta",
    [
        "/p/prueba/ajustes/database_url/confirmar?valor=on",
        "/p/prueba/ajustes/telegram_bot_token/confirmar?valor=on",
        "/p/prueba/ajustes/publicacion_modo/confirmar?valor=on",  # valor que no corresponde al ajuste
        "/p/prueba/ajustes/shorts_automaticos/confirmar?valor=programar",
        "/p/prueba/ajustes/shorts_automaticos/confirmar?valor=",
        "/p/prueba/ajustes/shorts_automaticos/confirmar",
    ],
)
def test_la_confirmacion_rechaza_lo_que_no_se_puede_cambiar(f, ruta):
    r = f.cliente().get(ruta)
    assert r.status_code == 303 and r.headers["location"].endswith("invalido")


def test_cambiar_un_interruptor_lo_guarda_y_solo_la_nocturna_toca_la_programacion(f):
    c = f.cliente()
    r = c.post("/p/prueba/ajustes/shorts_automaticos", content="valor=on", headers=FORM)
    assert (
        r.headers["location"] == "/p/prueba/ajustes?aviso=hecho"
        and f.guardados == [("shorts_automaticos", True)]
        and f.aplicadas == 0
    )
    r = c.post("/p/prueba/ajustes/publicacion_modo", content="valor=programar", headers=FORM)
    assert f.guardados[-1] == ("publicacion_modo", "programar") and f.aplicadas == 0
    r = c.post("/p/prueba/ajustes/corrida_nocturna_activa", content="valor=on", headers=FORM)
    assert r.headers["location"].endswith("hecho") and f.aplicadas == 1


def test_poner_lo_que_ya_estaba_no_escribe_nada(f):
    r = f.cliente().post("/p/prueba/ajustes/shorts_automaticos", content="valor=off", headers=FORM)
    assert r.headers["location"].endswith("igual") and f.guardados == []


@pytest.mark.parametrize(
    ("clave", "cuerpo"),
    [
        ("database_url", "valor=on"),
        ("telegram_bot_token", "valor=on"),
        ("shorts_automaticos", "valor=programar"),
        ("shorts_automaticos", "valor=1"),
        ("shorts_automaticos", ""),
        ("publicacion_modo", "valor=on"),
    ],
)
def test_no_se_puede_cambiar_lo_que_no_es_un_interruptor(f, clave, cuerpo):
    r = f.cliente().post(f"/p/prueba/ajustes/{clave}", content=cuerpo, headers=FORM)
    assert r.headers["location"].endswith("invalido") and f.guardados == [] and f.aplicadas == 0


def test_si_no_se_puede_aplicar_la_programacion_avisa_pero_queda_guardado(f):
    f.falla_aplicar = True
    r = f.cliente().post(
        "/p/prueba/ajustes/corrida_nocturna_activa", content="valor=on", headers=FORM
    )
    assert r.headers["location"].endswith("sinaplicar") and f.guardados == [
        ("corrida_nocturna_activa", True)
    ]
    assert "al reiniciar" in f.cliente().get("/p/prueba/ajustes?aviso=sinaplicar").text


def test_un_fallo_al_guardar_no_da_500(f):
    op = f.op()
    op.guardar = lambda c, v: (_ for _ in ()).throw(OSError("disco lleno"))
    app = crear_app(ajustes=lambda: Settings(), estado=lambda a, p: {}, operaciones_ajustes=op)
    c = TestClient(app, base_url="http://127.0.0.1:8742", follow_redirects=False)
    assert (
        c.post("/p/prueba/ajustes/shorts_automaticos", content="valor=on", headers=FORM)
        .headers["location"]
        .endswith("error")
    )


def test_los_cambios_rechazan_envios_de_otras_webs(f):
    c = f.cliente()
    for cabeceras in ({"sec-fetch-site": "cross-site"}, {"origin": "https://malvado.example"}):
        assert (
            c.post(
                "/p/prueba/ajustes/corrida_nocturna_activa",
                content="valor=on",
                headers={**FORM, **cabeceras},
            ).status_code
            == 403
        )
    assert f.guardados == [] and f.aplicadas == 0


def test_de_principio_a_fin_con_el_fichero_real_y_la_programacion_simulada(f, monkeypatch):
    llamadas = []
    monkeypatch.setattr(ajustes, "_aplicar_programacion", lambda: llamadas.append(1))
    app = crear_app(
        ajustes=lambda: Settings(),
        estado=lambda a, p: {},
        operaciones_ajustes=OperacionesAjustes(aplicar_programacion=lambda: llamadas.append(1)),
    )
    c = TestClient(app, base_url="http://127.0.0.1:8742", follow_redirects=False)
    assert (
        c.post("/p/prueba/ajustes/corrida_nocturna_activa", content="valor=on", headers=FORM)
        .headers["location"]
        .endswith("hecho")
    )
    assert cargar().corrida_nocturna_activa is True and llamadas == [1]
    pagina = c.get("/p/prueba/ajustes").text
    assert (
        "Activado" in pagina
        and "elegido en el panel" in pagina
        and "corrida_nocturna_activa" in pagina
    )
    assert (
        c.post("/p/prueba/ajustes/corrida_nocturna_activa", content="valor=off", headers=FORM)
        .headers["location"]
        .endswith("hecho")
    )
    assert cargar().corrida_nocturna_activa is False and llamadas == [1, 1]


def test_aplicar_nocturna_activa_o_quita_solo_esa_programacion(monkeypatch):
    from fabrica.orquestacion import programacion

    aplicadas, borradas = [], []
    monkeypatch.setattr(
        programacion.DBOS, "apply_schedules", lambda s: aplicadas.append(s), raising=False
    )
    monkeypatch.setattr(
        programacion.DBOS, "delete_schedule", lambda n: borradas.append(n), raising=False
    )
    monkeypatch.setattr(programacion, "perfiles_con_bot", lambda: ["prueba"])
    monkeypatch.setattr(programacion.DBOS, "list_schedules", lambda **k: [], raising=False)
    programacion.aplicar_nocturna()  # desactivada: quita la programación
    assert borradas == ["fabrica-nocturna", "fabrica-nocturna-prueba"] and aplicadas == []
    ajustes.guardar("corrida_nocturna_activa", True)
    programacion.aplicar_nocturna()
    assert [s["schedule_name"] for s in aplicadas[0]] == ["fabrica-nocturna-prueba"]
    assert aplicadas[0][0]["schedule"] == cargar().cron_nocturno


def test_si_no_se_puede_quitar_la_programacion_el_fallo_llega_a_quien_llama(monkeypatch):
    from fabrica.orquestacion import programacion

    def cae(nombre):
        raise ConnectionError("base caída")

    monkeypatch.setattr(programacion.DBOS, "delete_schedule", cae, raising=False)
    with pytest.raises(ConnectionError):  # el panel dirá «no se pudo aplicar», no «hecho»
        programacion.aplicar_nocturna()


def test_al_arrancar_un_fallo_con_la_nocturna_no_impide_que_la_fabrica_funcione(monkeypatch):
    from fabrica.orquestacion import programacion

    monkeypatch.setattr(programacion.DBOS, "register_queue", lambda *a, **k: None, raising=False)
    monkeypatch.setattr(programacion.DBOS, "apply_schedules", lambda s: None, raising=False)
    monkeypatch.setattr(
        programacion.DBOS,
        "delete_schedule",
        lambda n: (_ for _ in ()).throw(ConnectionError("x")),
        raising=False,
    )
    programacion.aplicar_programacion()  # no lanza


def test_la_version_del_flujo_se_subio_al_anadir_el_paso_de_los_shorts():
    from fabrica.orquestacion.arranque import VERSION_FLUJO

    assert int(VERSION_FLUJO) >= 6
