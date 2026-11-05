"""Cliente mínimo de ElevenLabs (texto a voz con tiempos por carácter), por httpx y sin SDK.

La clave nunca aparece en logs ni en errores: solo viaja en la cabecera `xi-api-key`.
"""

import base64
import binascii
import re
from dataclasses import dataclass

import httpx

from fabrica.llm.consumo import registrar_uso
from fabrica.settings import Settings

URL = "https://api.elevenlabs.io"
MODELO = "eleven_multilingual_v2"
FORMATO = "mp3_44100_128"
MODELO_REGISTRO = f"elevenlabs/{MODELO}"
# Estilo alto para una locución enérgica y segura; la estabilidad media hace que respete la puntuación.
AJUSTES_VOZ = {
    "stability": 0.4,
    "similarity_boost": 0.8,
    "style": 0.7,
    "use_speaker_boost": True,
    "speed": 0.88,
}
# Silencio explícito tras cada signo: a estilo alto la voz se come las pausas que marca la puntuación.
PAUSA_COMA_S = 0.2
PAUSA_PUNTO_S = 0.5
_COMA = re.compile(r"([,;:])\s")
_PUNTO = re.compile(r"([.?!])\s")
_ETIQUETA = re.compile(r"^(<break|time=\"[\d.]+s\"|/>)$")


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


def con_pausas(texto: str) -> str:
    """Añade un silencio explícito tras comas y puntos para que la voz respete la puntuación."""
    texto = _COMA.sub(lambda m: f'{m.group(1)} <break time="{PAUSA_COMA_S}s" /> ', texto)
    return _PUNTO.sub(lambda m: f'{m.group(1)} <break time="{PAUSA_PUNTO_S}s" /> ', texto)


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
) -> Voz:
    """Convierte el texto en voz y devuelve el mp3 con el tiempo de cada palabra."""
    if not ajustes.elevenlabs_api_key or not ajustes.elevenlabs_voice_id:
        raise ErrorVoz(
            "Faltan ELEVENLABS_API_KEY o ELEVENLABS_VOICE_ID en ~/.config/mi-fabrica/env"
        )
    enviado = con_pausas(texto)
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
                    "text": enviado,
                    "model_id": MODELO,
                    "language_code": "es",
                    "voice_settings": AJUSTES_VOZ,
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
        palabras = [
            p for p in palabras_de_alineacion(datos["alignment"]) if not _ETIQUETA.match(p.texto)
        ]
    except (ValueError, KeyError, TypeError, binascii.Error) as e:
        raise ErrorVoz(f"Respuesta de ElevenLabs no válida ({type(e).__name__})") from None
    if not audio or not palabras:
        raise ErrorVoz("ElevenLabs devolvió audio o alineación vacíos")
    # Los caracteres de voz se anotan como entrada del modelo de voz, sin coste conocido.
    registrar_uso(MODELO_REGISTRO, len(enviado), None)
    return Voz(audio=audio, palabras=palabras, caracteres=len(enviado))
