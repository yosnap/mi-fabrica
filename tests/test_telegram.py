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


def test_los_datos_del_boton_caben_en_64_bytes_en_el_peor_caso():
    from datetime import date

    from fabrica.orquestacion.eventos import DECISIONES, run_id_para

    run_id = run_id_para("x" * 32, date(2026, 11, 3), "235959")
    for decision in DECISIONES:
        datos = datos_callback(decision, run_id)
        assert len(datos.encode()) <= 64
        assert leer_callback(datos) == (run_id, decision)


@pytest.mark.parametrize("decision", ["aprobado", "rechazado", "aprobado_sin_video"])
def test_el_formato_antiguo_del_boton_se_sigue_leyendo(decision):
    assert leer_callback(f"ap:{decision}:fabrica-2026-11-03") == ("fabrica-2026-11-03", decision)


def test_enviar_aprobacion_lleva_botones():
    pet: list = []
    bot = Telegram(TOKEN, CHAT, cliente({"sendMessage": {"message_id": 7}}, pet))
    assert bot.enviar_aprobacion("fabrica-2026-11-03", "Paquete listo") == 7
    cuerpo = pet[0][1]
    botones = [
        b["callback_data"] for fila in cuerpo["reply_markup"]["inline_keyboard"] for b in fila
    ]
    assert botones == ["ap:a:fabrica-2026-11-03", "ap:r:fabrica-2026-11-03"]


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


def test_el_album_se_adapta_al_numero_de_imagenes(tmp_path):
    fotos = []
    for i in range(11):
        f = tmp_path / f"f{i}.png"
        f.write_bytes(b"PNG")
        fotos.append(f)
    llamadas: list[str] = []

    def manejador(req: httpx.Request) -> httpx.Response:
        llamadas.append(req.url.path.rsplit("/", 1)[-1])
        return httpx.Response(200, json={"ok": True, "result": []})

    bot = Telegram(TOKEN, CHAT, httpx.Client(transport=httpx.MockTransport(manejador)))
    bot.enviar_album(fotos[:1])
    bot.enviar_album(fotos[:10])
    bot.enviar_album(fotos)  # 11 -> dos álbumes de 6 y 5, nunca uno de una sola foto
    assert llamadas == ["sendPhoto", "sendMediaGroup", "sendMediaGroup", "sendMediaGroup"]


def test_escuchar_sobrevive_a_una_respuesta_inesperada():
    import threading

    class EventoSinEspera(threading.Event):
        def wait(self, timeout=None):  # no esperar de verdad entre reintentos
            return self.is_set()

    parar = EventoSinEspera()
    respuestas = [
        {"ok": True, "result": [{"sin_update_id": 1}]},  # provoca un KeyError dentro del bucle
        {"ok": True, "result": [{"update_id": 5, "callback_query": callback()}]},
    ]
    vistas: list[tuple] = []

    def manejador(req: httpx.Request) -> httpx.Response:
        metodo = req.url.path.rsplit("/", 1)[-1]
        if metodo != "getUpdates":
            return httpx.Response(200, json={"ok": True, "result": True})
        if not respuestas:
            parar.set()
            return httpx.Response(200, json={"ok": True, "result": []})
        return httpx.Response(200, json=respuestas.pop(0))

    bot = Telegram(TOKEN, CHAT, httpx.Client(transport=httpx.MockTransport(manejador)))
    bot.escuchar(lambda *a: vistas.append(a), parar)  # no debe lanzar ni quedarse colgado
    assert vistas == [("r1", "aprobado", "Paulo")]


def _cliente_multipart(peticiones: list) -> httpx.Client:
    def manejar(req: httpx.Request) -> httpx.Response:
        peticiones.append((req.url.path.rsplit("/", 1)[-1], req.content))
        return httpx.Response(200, json={"ok": True, "result": True})

    return httpx.Client(transport=httpx.MockTransport(manejar))


def test_enviar_video_con_streaming_y_texto(tmp_path):
    pet: list = []
    video = tmp_path / "reel.mp4"
    video.write_bytes(b"mp4")
    Telegram(TOKEN, CHAT, _cliente_multipart(pet)).enviar_video(video, "Reel (0:41)")
    metodo, cuerpo = pet[0]
    assert metodo == "sendVideo"
    assert b'name="supports_streaming"' in cuerpo and b"true" in cuerpo
    assert b"Reel (0:41)" in cuerpo and b"mp4" in cuerpo


def test_enviar_video_rechaza_el_que_supera_50_mb_sin_filtrar_el_token(tmp_path, monkeypatch):
    from fabrica.canales import telegram

    video = tmp_path / "reel.mp4"
    video.write_bytes(b"mp4")
    monkeypatch.setattr(telegram, "VIDEO_MAX_BYTES", 1)
    pet: list = []
    with pytest.raises(ErrorTelegram, match="50 MB") as e:
        Telegram(TOKEN, CHAT, _cliente_multipart(pet)).enviar_video(video)
    assert TOKEN not in str(e.value) and pet == []


def test_enviar_video_no_filtra_el_token_si_falla_el_transporte(tmp_path):
    def roto(req: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(f"fallo en {req.url}")

    video = tmp_path / "reel.mp4"
    video.write_bytes(b"mp4")
    bot = Telegram(TOKEN, CHAT, httpx.Client(transport=httpx.MockTransport(roto)))
    with pytest.raises(ErrorTelegram) as e:
        bot.enviar_video(video)
    assert TOKEN not in str(e.value)


def test_callback_de_competidor_ida_y_vuelta():
    from fabrica.canales.telegram import datos_competidor, leer_competidor

    assert leer_competidor(datos_competidor("aprobado", 17)) == (17, "aprobado")
    assert len(datos_competidor("descartado", 10**12).encode()) <= 64


@pytest.mark.parametrize(
    "datos", ["", "ap:aprobado:r", "cp:quizas:3", "cp:aprobado:abc", "cp:aprobado"]
)
def test_callback_de_competidor_ajeno_se_ignora(datos):
    from fabrica.canales.telegram import leer_competidor

    assert leer_competidor(datos) is None


def test_enviar_competidor_lleva_dos_botones():
    pet: list = []
    bot = Telegram(TOKEN, CHAT, cliente({"sendMessage": {"message_id": 1}}, pet))
    bot.enviar_competidor(9, "Canal propuesto")
    teclado = pet[0][1]["reply_markup"]["inline_keyboard"]
    assert [b[0]["callback_data"] for b in teclado] == ["cp:aprobado:9", "cp:descartado:9"]


def _clic(datos: str, usuario: int = CHAT) -> dict:
    return {
        "id": "cb1",
        "from": {"id": usuario, "first_name": "Paulo"},
        "message": {"message_id": 5, "chat": {"id": CHAT}, "text": "Canal propuesto"},
        "data": datos,
    }


def test_clic_en_competidor_se_registra_y_edita_el_mensaje():
    pet: list = []
    recibidas: list = []
    bot = Telegram(TOKEN, CHAT, cliente({}, pet))
    bot._procesar(
        _clic("cp:aprobado:9"),
        lambda *a: pytest.fail("no es una corrida"),
        lambda i, d: recibidas.append((i, d)) or True,
    )
    assert recibidas == [(9, "aprobado")]
    metodos = [m for m, _ in pet]
    assert "editMessageText" in metodos
    assert "Se vigilará" in next(c["text"] for m, c in pet if m == "editMessageText")


def test_clic_en_competidor_ya_decidido_no_edita():
    pet: list = []
    bot = Telegram(TOKEN, CHAT, cliente({}, pet))
    bot._procesar(_clic("cp:descartado:9"), lambda *a: None, lambda i, d: False)
    assert "editMessageText" not in [m for m, _ in pet]


def test_clic_de_otro_usuario_en_competidor_se_ignora():
    pet: list = []
    registrado: list = []
    bot = Telegram(TOKEN, CHAT, cliente({}, pet))
    bot._procesar(
        _clic("cp:aprobado:9", usuario=999),
        lambda *a: None,
        lambda i, d: registrado.append(i) or True,
    )
    assert registrado == []


def test_callback_de_idea_ida_y_vuelta_y_ajenos():
    from fabrica.canales.telegram import datos_idea, leer_idea

    assert leer_idea(datos_idea("guardada", 4)) == (4, "guardada")
    assert len(datos_idea("descartada", 10**12).encode()) <= 64
    for ajeno in ["", "cp:aprobado:4", "id:quizas:4", "id:guardada:x", "id:guardada"]:
        assert leer_idea(ajeno) is None


def test_enviar_idea_lleva_dos_botones():
    pet: list = []
    bot = Telegram(TOKEN, CHAT, cliente({"sendMessage": {"message_id": 1}}, pet))
    bot.enviar_idea(9, "Idea propuesta")
    teclado = pet[0][1]["reply_markup"]["inline_keyboard"]
    assert [b[0]["callback_data"] for b in teclado] == ["id:guardada:9", "id:descartada:9"]


def test_clic_en_idea_se_registra_y_no_toca_a_competidores():
    pet: list = []
    ideas: list = []
    bot = Telegram(TOKEN, CHAT, cliente({}, pet))
    bot._procesar(
        _clic("id:guardada:9"),
        lambda *a: pytest.fail("no es una corrida"),
        lambda *a: pytest.fail("no es un competidor"),
        lambda i, d: ideas.append((i, d)) or True,
    )
    assert ideas == [(9, "guardada")]
    assert "Guardada" in next(c["text"] for m, c in pet if m == "editMessageText")


def test_clic_en_idea_sin_gestor_responde_no_disponible():
    pet: list = []
    bot = Telegram(TOKEN, CHAT, cliente({}, pet))
    bot._procesar(_clic("id:descartada:9"), lambda *a: None)
    assert "No disponible" in next(c["text"] for m, c in pet if m == "answerCallbackQuery")


def test_el_mensaje_editado_no_supera_el_limite_de_telegram():
    pet: list = []
    bot = Telegram(TOKEN, CHAT, cliente({}, pet))
    clic = _clic("id:guardada:9")
    clic["message"]["text"] = "á" * 4090
    bot._procesar(clic, lambda *a: None, None, lambda i, d: True)
    editado = next(c["text"] for m, c in pet if m == "editMessageText")
    assert len(editado) < 4096


@pytest.mark.parametrize("datos", ["id:guardada:²", "cp:aprobado:٣"])
def test_digitos_raros_no_se_tratan_como_ids(datos):
    from fabrica.canales.telegram import leer_competidor, leer_idea

    assert leer_idea(datos) is None and leer_competidor(datos) is None


def test_si_el_manejador_del_boton_falla_se_avisa_y_no_se_edita():
    pet: list = []
    bot = Telegram(TOKEN, CHAT, cliente({}, pet))

    def falla(i, d):
        raise RuntimeError("base caída")

    bot._procesar(_clic("id:guardada:9"), lambda *a: None, None, falla)
    metodos = [m for m, _ in pet]
    assert "editMessageText" not in metodos
    assert "Error" in next(c["text"] for m, c in pet if m == "answerCallbackQuery")


def _mensaje(
    texto: str,
    usuario: int = CHAT,
    chat: int = CHAT,
    cita: str | None = "Rechazado r1. ¿Qué ha fallado?",
) -> dict:
    msg = {"from": {"id": usuario}, "chat": {"id": chat}, "text": texto}
    if cita is not None:
        msg["reply_to_message"] = {"text": cita, "from": {"is_bot": True}}
    return msg


def test_respuesta_del_chat_autorizado_llega_al_manejador_con_el_texto_citado():
    pet: list = []
    recibidos: list = []
    bot = Telegram(TOKEN, CHAT, cliente({}, pet))
    bot._procesar_texto(
        _mensaje("  Demasiado largo el gancho "),
        lambda t, c: recibidos.append((t, c)) or "Anotado",
    )
    assert recibidos == [("Demasiado largo el gancho", "Rechazado r1. ¿Qué ha fallado?")]
    assert [m for m, _ in pet] == ["sendMessage"]


@pytest.mark.parametrize(
    "msg",
    [
        _mensaje("hola", usuario=7),
        _mensaje("hola", chat=7),
        _mensaje("/start"),
        _mensaje("   "),
        _mensaje("suelto", cita=None),
        {**_mensaje("x"), "reply_to_message": {"text": "mío", "from": {"is_bot": False}}},
    ],
)
def test_texto_ajeno_comando_o_no_respondido_al_bot_se_ignora(msg):
    pet: list = []
    bot = Telegram(TOKEN, CHAT, cliente({}, pet))
    bot._procesar_texto(msg, lambda t, c: pytest.fail("no debe llamarse"))
    assert pet == []


def test_texto_sin_manejador_o_con_manejador_roto_no_tumba_el_bot():
    bot = Telegram(TOKEN, CHAT, cliente({}, []))
    bot._procesar_texto(_mensaje("x"), None)
    bot._procesar_texto(_mensaje("x"), lambda t, c: 1 / 0)
    bot._procesar_texto(None, lambda t, c: "r")


def test_el_texto_se_recorta_a_500_caracteres():
    recibidos: list = []
    bot = Telegram(TOKEN, CHAT, cliente({}, []))
    bot._procesar_texto(_mensaje("a" * 900), lambda t, c: recibidos.append(t))
    assert len(recibidos[0]) == 500


def test_clic_en_un_boton_de_otro_perfil_responde_que_es_de_otro_perfil():
    from fabrica.canales.telegram import RESPUESTA_AJENA, DecisionAjena

    def ajeno(*a):
        raise DecisionAjena("de otro perfil")

    pet: list = []
    bot = Telegram(TOKEN, CHAT, cliente({}, pet))
    bot._procesar(_clic("cp:aprobado:9"), lambda *a: None, ajeno)
    bot._procesar(_clic("id:guardada:4"), lambda *a: None, None, ajeno)
    respuestas = [c["text"] for m, c in pet if m == "answerCallbackQuery"]
    assert respuestas == [RESPUESTA_AJENA, RESPUESTA_AJENA]
    assert "editMessageText" not in [m for m, _ in pet]
