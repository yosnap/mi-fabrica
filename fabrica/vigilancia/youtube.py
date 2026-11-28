"""YouTube Data API v3: canales candidatos y vídeos recientes con sus métricas.

Cuota gratuita de 10.000 unidades al día: buscar canales cuesta 100 y el resto 1. Los errores
nunca incluyen la URL, porque lleva la clave.
"""

from datetime import datetime

import httpx

from fabrica.senales.modelos import Bruta, limpiar_texto
from fabrica.vigilancia.modelos import Candidato, ErrorFuente, Pieza, parseo_seguro

API = "https://www.googleapis.com/youtube/v3"
VIDEOS_POR_CANAL = 10


def _entero(valor: str | None) -> int | None:
    return int(valor) if valor and valor.isdigit() else None


class YouTube:
    def __init__(self, clave: str, http: httpx.Client | None = None) -> None:
        if not clave:
            raise ErrorFuente("youtube: falta YOUTUBE_API_KEY")
        self._clave = clave
        self._http = http or httpx.Client(timeout=30)

    def _get(self, ruta: str, **params: str | int) -> dict:
        try:
            r = self._http.get(f"{API}/{ruta}", params={**params, "key": self._clave})
        except httpx.HTTPError as e:
            raise ErrorFuente(f"youtube {ruta}: {type(e).__name__}") from None
        if r.status_code != 200:
            try:
                error = r.json().get("error", {})
                razon = (error.get("errors") or [{}])[0].get("reason", "")
                motivo = f"{error.get('message', '')[:100]} {razon}".strip()
            except (ValueError, AttributeError, IndexError, TypeError):
                motivo = ""
            raise ErrorFuente(f"youtube {ruta}: HTTP {r.status_code} {motivo}".strip())
        try:
            return r.json()
        except ValueError:
            raise ErrorFuente(f"youtube {ruta}: la respuesta no es JSON") from None

    @parseo_seguro
    def buscar_canales(self, consulta: str, maximo: int = 8) -> list[Candidato]:
        """Canales que responden a la consulta, con descripción y suscriptores."""
        encontrados = self._get(
            "search", part="snippet", type="channel", q=consulta, maxResults=maximo
        ).get("items", [])
        ids = [i["id"]["channelId"] for i in encontrados if i.get("id", {}).get("channelId")]
        if not ids:
            return []
        detalle = self._get("channels", part="snippet,statistics", id=",".join(ids)).get(
            "items", []
        )
        return [
            Candidato(
                plataforma="youtube",
                identificador=c["id"],
                nombre=c["snippet"]["title"],
                url=f"https://www.youtube.com/channel/{c['id']}",
                descripcion=c["snippet"].get("description", "")[:300],
                seguidores=(
                    None
                    if c["statistics"].get("hiddenSubscriberCount")
                    else _entero(c["statistics"].get("subscriberCount"))
                ),
            )
            for c in detalle
        ]

    @parseo_seguro
    def textos_de_canal(self, canal: str, maximo: int = 5) -> str:
        """Descripción del canal y de sus últimos vídeos: ahí suelen enlazar sus otras redes."""
        if not canal.startswith("UC"):
            raise ErrorFuente(f"youtube: identificador de canal no válido: {canal[:20]}")
        textos = [
            c["snippet"].get("description", "")
            for c in self._get("channels", part="snippet", id=canal).get("items", [])
        ]
        subidas = self._get(
            "playlistItems", part="contentDetails", playlistId="UU" + canal[2:], maxResults=maximo
        ).get("items", [])
        ids = [i["contentDetails"]["videoId"] for i in subidas if "videoId" in i["contentDetails"]]
        if ids:
            videos = self._get("videos", part="snippet", id=",".join(ids)).get("items", [])
            textos += [v["snippet"].get("description", "") for v in videos]
        return "\n".join(textos)

    @parseo_seguro
    def piezas_recientes(self, canal: str, maximo: int = VIDEOS_POR_CANAL) -> list[Pieza]:
        """Últimos vídeos del canal. La lista de subidas de un canal es su id con UC cambiado por UU."""
        if not canal.startswith("UC"):
            raise ErrorFuente(f"youtube: identificador de canal no válido: {canal[:20]}")
        subidas = self._get(
            "playlistItems", part="contentDetails", playlistId="UU" + canal[2:], maxResults=maximo
        ).get("items", [])
        ids = [i["contentDetails"]["videoId"] for i in subidas if "videoId" in i["contentDetails"]]
        if not ids:
            return []
        videos = self._get("videos", part="snippet,statistics", id=",".join(ids)).get("items", [])
        return [
            Pieza(
                plataforma="youtube",
                id_externo=v["id"],
                url=f"https://www.youtube.com/watch?v={v['id']}",
                titulo=v["snippet"]["title"],
                publicado=datetime.fromisoformat(v["snippet"]["publishedAt"]),
                vistas=_entero(v["statistics"].get("viewCount")),
                likes=_entero(v["statistics"].get("likeCount")),
                comentarios=_entero(v["statistics"].get("commentCount")),
                descripcion=v["snippet"].get("description") or "",
            )
            for v in videos
        ]

    @parseo_seguro
    def comentarios(self, video: str, titulo: str = "", maximo: int = 30) -> list[Bruta]:
        """Comentarios principales de un vídeo, los más relevantes primero. Sin autor: solo el texto.
        Un vídeo con los comentarios cerrados devuelve una lista vacía, no un fallo."""
        try:
            hilos = self._get(
                "commentThreads",
                part="snippet",
                videoId=video,
                maxResults=maximo,
                order="relevance",
                textFormat="plainText",
            ).get("items", [])
        except ErrorFuente as e:
            # Solo estos dos motivos son «sin comentarios»; una cuota agotada o una clave mala también
            # dan 403 y deben verse como fallo.
            if "commentsDisabled" in str(e) or "videoNotFound" in str(e):
                return []
            raise
        brutas = []
        for h in hilos:
            c = h["snippet"]["topLevelComment"]
            texto = c["snippet"]["textDisplay"].strip()
            if texto:
                brutas.append(
                    Bruta(
                        fuente="youtube",
                        id_externo=h["id"],
                        url=f"https://www.youtube.com/watch?v={video}",
                        texto=limpiar_texto(texto),
                        origen=titulo[:140],
                        publicado=datetime.fromisoformat(c["snippet"]["publishedAt"]),
                    )
                )
        return brutas
