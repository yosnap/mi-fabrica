"""TikTok por yt-dlp: lista el perfil público de un usuario con las métricas de cada vídeo.

TikTok no ofrece búsqueda de cuentas por este medio, así que los competidores de TikTok los añade
Paulo a mano (`fabrica competencia anadir tiktok <usuario>`). Si TikTok bloquea o cambia la web,
el fallo se informa como ErrorFuente y la vigilancia sigue con las demás fuentes.
"""

import json
import re
import subprocess
import sys
from collections.abc import Callable
from datetime import UTC, datetime

from fabrica.vigilancia.modelos import Candidato, ErrorFuente, Pieza, parseo_seguro

VIDEOS_POR_PERFIL = 10
TIEMPO_MAXIMO = 120
_USUARIO = re.compile(r"^[A-Za-z0-9_.]{2,24}$")

# Recibe los argumentos de yt-dlp y devuelve su salida estándar; en los tests se sustituye.
Ejecutar = Callable[[list[str]], str]


def usuario_valido(texto: str) -> str:
    """Quita la arroba y comprueba que es un nombre de usuario de TikTok, no una URL ni una opción."""
    usuario = texto.strip().removeprefix("@")
    if not _USUARIO.fullmatch(usuario):
        raise ErrorFuente(f"tiktok: usuario no válido ({texto[:30]!r})")
    return usuario


def _ejecutar(args: list[str]) -> str:
    try:
        r = subprocess.run(
            [sys.executable, "-m", "yt_dlp", *args],
            capture_output=True,
            text=True,
            timeout=TIEMPO_MAXIMO,
            check=False,
        )
    except (subprocess.TimeoutExpired, OSError) as e:
        raise ErrorFuente(f"tiktok: {type(e).__name__}") from None
    if r.returncode != 0:
        ultima = (r.stderr.strip().splitlines() or [""])[-1][:160]
        raise ErrorFuente(f"tiktok: yt-dlp falló ({ultima})")
    return r.stdout


class TikTok:
    def __init__(self, ejecutar: Ejecutar | None = None) -> None:
        self._ejecutar = ejecutar or _ejecutar

    def _perfil(self, usuario: str, maximo: int) -> dict:
        salida = self._ejecutar(
            [
                "--flat-playlist",
                "-J",
                "--playlist-end",
                str(maximo),
                "--no-warnings",
                f"https://www.tiktok.com/@{usuario}",
            ]
        )
        try:
            datos = json.loads(salida)
        except ValueError:
            raise ErrorFuente("tiktok: la respuesta no es JSON") from None
        if not isinstance(datos, dict):
            raise ErrorFuente("tiktok: respuesta inesperada")
        return datos

    @parseo_seguro
    def candidato(self, usuario: str) -> Candidato:
        """Datos básicos de una cuenta para darla de alta como competidor."""
        usuario = usuario_valido(usuario)
        datos = self._perfil(usuario, 1)
        primero = (datos.get("entries") or [{}])[0]
        return Candidato(
            plataforma="tiktok",
            identificador=usuario.lower(),
            nombre=f"@{usuario}",
            url=f"https://www.tiktok.com/@{usuario}",
            descripcion=str(primero.get("channel") or datos.get("title") or "")[:300],
        )

    @parseo_seguro
    def piezas_recientes(self, usuario: str, maximo: int = VIDEOS_POR_PERFIL) -> list[Pieza]:
        usuario = usuario_valido(usuario)
        datos = self._perfil(usuario, maximo)
        return [
            Pieza(
                plataforma="tiktok",
                id_externo=str(e["id"]),
                url=e.get("webpage_url") or f"https://www.tiktok.com/@{usuario}/video/{e['id']}",
                titulo=str(e.get("description") or e.get("title") or "")[:300],
                publicado=(
                    datetime.fromtimestamp(e["timestamp"], UTC) if e.get("timestamp") else None
                ),
                vistas=e.get("view_count"),
                likes=e.get("like_count"),
                comentarios=e.get("comment_count"),
            )
            for e in datos.get("entries", [])
        ]
