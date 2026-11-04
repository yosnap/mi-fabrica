import json

import httpx
import pytest

from fabrica.canales.telegram import ErrorTelegram, Telegram, datos_callback, leer_callback

TOKEN = "123456:SECRETO-DE-PRUEBA"
CHAT = 42


def cliente(respuestas: dict, peticiones: list) -> httpx.Client:
    def manejar(req: httpx.Request) -> httpx.Response:
        metodo = req.url.path.rsplit("/", 1)[-1]
        peticiones.append((metodo, json.loads(req.content)))
        return httpx.Response(200, json={"ok": True, "result": respuestas.get(metodo, True)})

    return httpx.Client(transport=httpx.MockTransport(manejar))


def test_callback_ida_y_vuelta():
    assert leer_callback(datos_callback("aprobado", "fabrica-2026-11-03")) == (
        "fabrica-2026-11-03",
        "aprobado",
    )


@pytest.mark.parametrize("datos", ["", "x:aprobado:r", "ap:quizas:r", "ap:aprobado"])
def test_callback_ajeno_se_ignora(datos):
    assert leer_callback(datos) is None


def test_los_datos_del_boton_caben_en_64_bytes():
    assert len(datos_callback("aprobado_sin_video", "fabrica-2026-11-03-235959").encode()) <= 64


def test_enviar_aprobacion_lleva_botones():
    pet: list = []
    bot = Telegram(TOKEN, CHAT, cliente({"sendMessage": {"message_id": 7}}, pet))
    assert bot.enviar_aprobacion("fabrica-2026-11-03", "Paquete listo") == 7
    cuerpo = pet[0][1]
    botones = [
        b["callback_data"] for fila in cuerpo["reply_markup"]["inline_keyboard"] for b in fila
    ]
    assert botones == ["ap:aprobado:fabrica-2026-11-03", "ap:rechazado:fabrica-2026-11-03"]


def callback(origen=CHAT, chat=CHAT, datos="ap:aprobado:r1"):
    return {
        "id": "cb1",
        "from": {"id": origen, "first_name": "Paulo"},
        "data": datos,
        "message": {"message_id": 9, "text": "Paquete", "chat": {"id": chat}},
    }


def test_clic_autorizado_reenvia_la_decision():
    pet, recibidas = [], []
    bot = Telegram(TOKEN, CHAT, cliente({}, pet))
    bot._procesar(callback(), lambda *a: recibidas.append(a))
    assert recibidas == [("r1", "aprobado", "Paulo")]
    assert [m for m, _ in pet] == ["answerCallbackQuery", "editMessageText"]


def test_clic_de_otro_usuario_se_rechaza():
    pet, recibidas = [], []
    bot = Telegram(TOKEN, CHAT, cliente({}, pet))
    bot._procesar(callback(origen=999), lambda *a: recibidas.append(a))
    assert recibidas == []
    assert pet[0][1]["text"] == "No autorizado"


def test_sin_chat_configurado_nadie_puede_aprobar():
    recibidas = []
    bot = Telegram(TOKEN, None, cliente({}, []))
    bot._procesar(callback(), lambda *a: recibidas.append(a))
    assert recibidas == []


def test_el_error_no_filtra_el_token():
    def falla(req: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("sin red", request=req)

    bot = Telegram(TOKEN, CHAT, httpx.Client(transport=httpx.MockTransport(falla)))
    with pytest.raises(ErrorTelegram) as e:
        bot.enviar_texto("hola")
    assert TOKEN not in str(e.value)


def test_enviar_album_envia_las_imagenes_en_orden_sin_filtrar_el_token(tmp_path):
    import httpx
    import pytest

    from fabrica.canales.telegram import ErrorTelegram, Telegram

    fotos = []
    for i in range(3):
        f = tmp_path / f"slide-{i}.png"
        f.write_bytes(b"PNG" + bytes([i]))
        fotos.append(f)
    vistos = {}

    def manejador(req: httpx.Request) -> httpx.Response:
        vistos["ruta"] = req.url.path
        vistos["cuerpo"] = req.content
        return httpx.Response(200, json={"ok": True, "result": []})

    bot = Telegram("TOKEN-SECRETO", 42, httpx.Client(transport=httpx.MockTransport(manejador)))
    bot.enviar_album(fotos)
    assert vistos["ruta"].endswith("/sendMediaGroup")
    for i in range(3):
        assert f"attach://foto{i}".encode() in vistos["cuerpo"]
        assert f'filename="slide-{i}.png"'.encode() in vistos["cuerpo"]
    with pytest.raises(ErrorTelegram, match="entre 2 y 10"):
        bot.enviar_album(fotos[:1])

    malo = Telegram(
        "TOKEN-SECRETO",
        42,
        httpx.Client(
            transport=httpx.MockTransport(
                lambda r: httpx.Response(400, json={"ok": False, "description": "bad"})
            )
        ),
    )
    with pytest.raises(ErrorTelegram) as e:
        malo.enviar_album(fotos)
    assert "TOKEN-SECRETO" not in str(e.value)
