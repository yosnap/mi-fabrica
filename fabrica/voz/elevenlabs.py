"""Cliente mínimo de ElevenLabs (texto a voz con tiempos por carácter), por httpx y sin SDK.

La clave nunca aparece en logs ni en errores: solo viaja en la cabecera `xi-api-key`.
"""

import base64
import binascii
from dataclasses import dataclass

import httpx

from fabrica.llm.consumo import registrar_uso
from fabrica.settings import Settings
from fabrica.voz.union import unir_con_pausas

URL = "https://api.elevenlabs.io"
MODELO = "eleven_multilingual_v2"
FORMATO = "mp3_44100_128"
MODELO_REGISTRO = f"elevenlabs/{MODELO}"
PAUSA_ENTRE_FRAGMENTOS_S = 0.45
# Algo más lenta que la velocidad por defecto: a 1.0 la locución sale apurada.
AJUSTES_VOZ = {
    "stability": 0.5,
    "similarity_boost": 0.75,
    "style": 0.0,
    "use_speaker_boost": True,
    "speed": 0.93,
}


class ErrorVoz(RuntimeError):
    pass


@dataclass(frozen=True)
class Palabra:
    texto: str
    inicio: float
    fin: float


@dataclass(frozen=True)
class Voz:
    audio: bytes  # mp3
    palabras: list[Palabra]
    caracteres: int


def palabras_de_alineacion(alineacion: dict) -> list[Palabra]:
    """Agrupa la alineación por carácter en palabras (separadas por espacios en blanco)."""
    try:
        letras = alineacion["characters"]
        inicios = alineacion["character_start_times_seconds"]
        fines = alineacion["character_end_times_seconds"]
    except KeyError as e:
        raise ErrorVoz(f"La alineación de ElevenLabs no trae {e.args[0]}") from None
    if not len(letras) == len(inicios) == len(fines):
        raise ErrorVoz("La alineación de ElevenLabs tiene longitudes distintas")
    palabras: list[Palabra] = []
    actual, ini, fin = "", 0.0, 0.0
    for letra, a, b in zip(letras, inicios, fines, strict=True):
        if letra.isspace():
            if actual:
                palabras.append(Palabra(actual, ini, fin))
                actual = ""
            continue
        if not actual:
            ini = a
        actual += letra
        fin = b
    if actual:
        palabras.append(Palabra(actual, ini, fin))
    return palabras


def sintetizar(
    texto: str,
    ajustes: Settings,
    transporte: httpx.BaseTransport | None = None,
    anterior: str = "",
    siguiente: str = "",
) -> Voz:
    """Convierte el texto en voz y devuelve el mp3 con el tiempo de cada palabra."""
    if not ajustes.elevenlabs_api_key or not ajustes.elevenlabs_voice_id:
        raise ErrorVoz(
            "Faltan ELEVENLABS_API_KEY o ELEVENLABS_VOICE_ID en ~/.config/mi-fabrica/env"
        )
    try:
        with httpx.Client(
            base_url=URL,
            headers={"xi-api-key": ajustes.elevenlabs_api_key},
            timeout=180,
            transport=transporte,
        ) as http:
            r = http.post(
                f"/v1/text-to-speech/{ajustes.elevenlabs_voice_id}/with-timestamps",
                params={"output_format": FORMATO},
                json={
                    "text": texto,
                    "model_id": MODELO,
                    "language_code": "es",
                    "voice_settings": AJUSTES_VOZ,
                    **({"previous_text": anterior} if anterior else {}),
                    **({"next_text": siguiente} if siguiente else {}),
                },
            )
    except httpx.HTTPError as e:
        raise ErrorVoz(f"No se pudo contactar con ElevenLabs ({type(e).__name__})") from None
    if r.status_code >= 400:
        detalle = r.text.replace(ajustes.elevenlabs_api_key, "***")[:300]
        raise ErrorVoz(f"ElevenLabs respondió {r.status_code}: {detalle}")
    try:
        datos = r.json()
        audio = base64.b64decode(datos["audio_base64"], validate=True)
        palabras = palabras_de_alineacion(datos["alignment"])
    except (ValueError, KeyError, TypeError, binascii.Error) as e:
        raise ErrorVoz(f"Respuesta de ElevenLabs no válida ({type(e).__name__})") from None
    if not audio or not palabras:
        raise ErrorVoz("ElevenLabs devolvió audio o alineación vacíos")
    # Los caracteres de voz se anotan como entrada del modelo de voz, sin coste conocido.
    registrar_uso(MODELO_REGISTRO, len(texto), None)
    return Voz(audio=audio, palabras=palabras, caracteres=len(texto))


def sintetizar_fragmentos(
    fragmentos: list[str],
    ajustes: Settings,
    transporte: httpx.BaseTransport | None = None,
    pausa: float = PAUSA_ENTRE_FRAGMENTOS_S,
) -> Voz:
    """Voz de varios fragmentos con una pausa entre ellos; los tiempos de las palabras son globales.

    Cada fragmento se pide por separado (con el anterior y el siguiente como contexto para que la
    entonación enlace) y se unen con silencio, para que la locución respire entre ideas.
    """
    trozos = [f.strip() for f in fragmentos if f.strip()]
    voces = [
        sintetizar(
            t,
            ajustes,
            transporte,
            anterior=" ".join(trozos[max(0, i - 1) : i]),
            siguiente=" ".join(trozos[i + 1 : i + 2]),
        )
        for i, t in enumerate(trozos)
    ]
    audio, inicios = unir_con_pausas([v.audio for v in voces], pausa)
    palabras = [
        Palabra(p.texto, p.inicio + ini, p.fin + ini)
        for v, ini in zip(voces, inicios, strict=True)
        for p in v.palabras
    ]
    return Voz(audio=audio, palabras=palabras, caracteres=sum(v.caracteres for v in voces))
