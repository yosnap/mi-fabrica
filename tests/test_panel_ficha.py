"""Lo que la ficha aporta al panel: autor de las decisiones, marca y latido del bot."""

import os
from pathlib import Path

import httpx
import pytest

from fabrica.canales.telegram import Telegram
from fabrica.perfiles import ficha

BASE = 'nombre = "Otro"\nhermes = "otro"\nnicho = "n"\nperfil = "p"\n'


def _perfil(nombre: str, extra: str) -> None:
    carpeta = Path(os.environ["FABRICA_PERFILES_DIR"]) / nombre
    carpeta.mkdir(exist_ok=True)
    (carpeta / "perfil.toml").write_text(BASE + extra, encoding="utf-8")


def test_sin_bloques_opcionales_la_ficha_sigue_valiendo():
    f = ficha.cargar("prueba")
    assert f.autor_panel == "" and f.marca is None


def test_autor_y_marca_se_leen_de_la_ficha():
    _perfil(
        "otro",
        'autor_panel = "  Ana   Pérez "\n[marca]\ncolor = "#A1B2C3"\nlogo = "logo.png"\n',
    )
    f = ficha.cargar("otro")
    assert f.autor_panel == "Ana Pérez"
    assert f.marca == ficha.Marca(color="#a1b2c3", logo="logo.png")


@pytest.mark.parametrize(
    "extra",
    [
        "autor_panel = 3\n",
        'autor_panel = "' + "x" * 41 + '"\n',
        '[marca]\ncolor = "rojo"\n',
        '[marca]\ncolor = "#fff"\n',
        '[marca]\nlogo = "../logo.png"\n',
        '[marca]\nlogo = "logo.svg"\n',
        'marca = "azul"\n',
    ],
)
def test_valores_de_marca_o_autor_invalidos_se_rechazan(extra):
    _perfil("otro", extra)
    with pytest.raises(ficha.FichaInvalida):
        ficha.cargar("otro")


def _bot(respuestas: list[dict], parar) -> Telegram:
    def manejador(req: httpx.Request) -> httpx.Response:
        if not respuestas:
            parar.set()
            return httpx.Response(200, json={"ok": True, "result": []})
        return httpx.Response(200, json=respuestas.pop(0))

    return Telegram(
        "123:token-de-prueba", 1, httpx.Client(transport=httpx.MockTransport(manejador))
    )


def test_el_bot_anota_un_latido_al_escuchar():
    import threading

    parar = threading.Event()
    bot = _bot([{"ok": True, "result": []}], parar)
    assert bot.segundos_desde_latido() is None
    bot.escuchar(lambda *a: None, parar)
    edad = bot.segundos_desde_latido()
    assert edad is not None and 0 <= edad < 5


def test_otro_bot_no_hereda_el_latido():
    import threading

    parar = threading.Event()
    _bot([{"ok": True, "result": []}], parar).escuchar(lambda *a: None, parar)
    otro = Telegram(
        "999:otro-token",
        1,
        httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(500))),
    )
    assert otro.segundos_desde_latido() is None
