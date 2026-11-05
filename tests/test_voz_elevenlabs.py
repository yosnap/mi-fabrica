import base64
import json

import httpx
import pytest

from fabrica.settings import Settings
from fabrica.voz.elevenlabs import ErrorVoz, con_pausas, palabras_de_alineacion, sintetizar

CLAVE = "clave-secreta-123"


def _ajustes():
    return Settings(elevenlabs_api_key=CLAVE, elevenlabs_voice_id="voz1", _env_file=None)


def _alineacion(texto: str):
    return {
        "characters": list(texto),
        "character_start_times_seconds": [i * 0.1 for i in range(len(texto))],
        "character_end_times_seconds": [(i + 1) * 0.1 for i in range(len(texto))],
    }


def test_agrupa_caracteres_en_palabras_con_sus_tiempos():
    p = palabras_de_alineacion(_alineacion("Hola  mundo"))
    assert [x.texto for x in p] == ["Hola", "mundo"]
    assert p[0].inicio == 0 and p[0].fin == pytest.approx(0.4)
    assert p[1].inicio == pytest.approx(0.6) and p[1].fin == pytest.approx(1.1)


def test_alineacion_incompleta_es_error():
    with pytest.raises(ErrorVoz):
        palabras_de_alineacion({"characters": ["a"]})


def test_sintetiza_con_la_peticion_esperada_y_registra_caracteres(monkeypatch):
    vistas, usos = [], []
    monkeypatch.setattr("fabrica.voz.elevenlabs.registrar_uso", lambda *a: usos.append(a))

    def manejador(req: httpx.Request):
        vistas.append(req)
        return httpx.Response(
            200,
            json={
                "audio_base64": base64.b64encode(b"mp3").decode(),
                "alignment": _alineacion("Hola mundo"),
            },
        )

    voz = sintetizar("Hola mundo", _ajustes(), httpx.MockTransport(manejador))
    req = vistas[0]
    assert req.url.path == "/v1/text-to-speech/voz1/with-timestamps"
    assert req.url.params["output_format"] == "mp3_44100_128"
    assert req.headers["xi-api-key"] == CLAVE
    cuerpo = json.loads(req.content)
    assert cuerpo["model_id"] == "eleven_multilingual_v2" and cuerpo["language_code"] == "es"
    assert voz.audio == b"mp3" and len(voz.palabras) == 2 and voz.caracteres == 10
    assert usos == [("elevenlabs/eleven_multilingual_v2", 10, None)]


def test_un_error_http_no_filtra_la_clave():
    def manejador(req):
        return httpx.Response(401, text=f"clave {CLAVE} no válida")

    with pytest.raises(ErrorVoz) as e:
        sintetizar("Hola", _ajustes(), httpx.MockTransport(manejador))
    assert "401" in str(e.value) and CLAVE not in str(e.value)


def test_un_fallo_de_red_no_filtra_la_clave():
    def manejador(req):
        raise httpx.ConnectError(f"fallo con {CLAVE}")

    with pytest.raises(ErrorVoz) as e:
        sintetizar("Hola", _ajustes(), httpx.MockTransport(manejador))
    assert CLAVE not in str(e.value)


def test_sin_credenciales_falla_sin_llamar():
    with pytest.raises(ErrorVoz):
        sintetizar("Hola", Settings(_env_file=None))


def test_con_pausas_marca_silencio_tras_comas_y_puntos():
    assert con_pausas("Hola, mundo. Fin") == (
        'Hola, <break time="0.2s" /> mundo. <break time="0.5s" /> Fin'
    )


def test_las_etiquetas_de_pausa_no_llegan_a_las_palabras():
    enviado = con_pausas("Hola, mundo")

    def manejador(req: httpx.Request):
        assert json.loads(req.content)["text"] == enviado
        return httpx.Response(
            200,
            json={
                "audio_base64": base64.b64encode(b"mp3").decode(),
                "alignment": _alineacion(enviado),
            },
        )

    voz = sintetizar("Hola, mundo", _ajustes(), httpx.MockTransport(manejador))
    assert [p.texto for p in voz.palabras] == ["Hola,", "mundo"]
